"""All document parsing for Agent 1's offline pipeline lives here.

  parse_catalog(path)      Course catalog, Word (.docx) or PDF  -> AA-001 ... AA-011
  parse_portfolio(path)    ITIDA portfolio PDF (tracks 01-05)    -> AA-012 ... AA-016

Both return plain dicts. Turning them into courses.json / instructors.json / pricing_promotions.json /
schedules.csv, and merging the team's overrides.json, is done by ingest.py.
"""
import re
import unicodedata
from datetime import date
from pathlib import Path

import pdfplumber
from docx import Document

# ====================================================================== course catalog (Word / PDF)
NOT_LISTED = re.compile(r"^not (listed|stated)", re.I)
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
FACT_KEYS = {  # label in the document -> field name
    "Course ID": "course_id", "Title": "title_en", "Category (team-assigned)": "department",
    "Format": "format", "Venue": "venue", "Dates": "date_text", "Duration": "duration_text",
    "Price": "price_text", "Instructor": "instructors_text", "Instructors": "instructors_text",
    "Accreditation (as stated by the source)": "accreditation_text", "Skill level": "skill_level",
    "Prerequisites": "prerequisites_text", "Language": "language",
}
LIST_SECTIONS = {  # Heading 3 text -> course field (lists)
    "Target Audience": "target_audience", "Learning Outcomes": "learning_outcomes",
    "Practical Components": "practical_components", "Tools and Technologies": "tools",
    "Career Outcomes": "career_outcomes", "Benefits for Participants": "benefits",
    "Program Highlights": "highlights",
}
COMMA_FIELDS = {"tools", "career_outcomes"}   # written as ONE comma-separated paragraph in the document
_ABLE_TO = re.compile(r"^by (?:the end of|completing) .*?(?:will be able to|will)\s+(.+)$", re.I)


# ------------------------------------------------------------------ small parsers
def _val(s: str):
    s = s.strip()
    return None if not s or NOT_LISTED.match(s) else s


def parse_date_range(text):
    """'26 July - 2 Sep 2026' / '16 - 29 July 2026' / '27 Dec 25 - 26 Feb 26' -> (start, end) or (None, None)."""
    if not text:
        return None, None
    t = re.sub(r"\s+", " ", text.replace("–", "-")).strip()
    m = re.fullmatch(r"(\d{1,2})(?: ([A-Za-z]{3,9}))?(?: (\d{2,4}))? - (\d{1,2}) ([A-Za-z]{3,9}) (\d{2,4})", t)
    if not m:
        return None, None
    d1, m1, y1, d2, m2, y2 = m.groups()
    yr = lambda y: int(y) + 2000 if len(y) == 2 else int(y)
    mon = lambda s: MONTHS[s[:3].lower()]
    end = date(yr(y2), mon(m2), int(d2))
    start_month = mon(m1) if m1 else mon(m2)
    start_year = yr(y1) if y1 else yr(y2)
    if start_year == yr(y2) and date(start_year, start_month, int(d1)) > end:   # "28 Dec - 2 Jan 2026"
        start_year -= 1
    return date(start_year, start_month, int(d1)), end


def parse_price(text):
    m = re.search(r"([\d,]+)\s*EGP", text or "")
    return int(m.group(1).replace(",", "")) if m else None


def parse_duration_hours(text):
    m = re.search(r"(\d+)\s*hours?", text or "", re.I)
    return int(m.group(1)) if m else None


def parse_skill_level(text):
    """'Beginner-friendly (as described by the source)' -> 'Beginner'; anything else unknown -> None."""
    m = re.match(r"(beginner|intermediate|advanced)\b", text or "", re.I)
    return m.group(1).capitalize() if m else None


def parse_people(text):
    """'Dr. A, Consultant' or 'Dr. A (Title); Dr. B (Title)' -> [{"name", "title"}]."""
    if not text:
        return []
    out = []
    for part in re.split(r";\s*", text):
        m = re.fullmatch(r"(.+?)\s*\((.+)\)", part.strip())
        if m:
            out.append({"name": m.group(1).strip(), "title": m.group(2).strip()})
        else:
            name, _, title = part.partition(",")
            out.append({"name": name.strip(), "title": title.strip() or None})
    return out


def split_commas(text: str) -> list[str]:
    """'a, b (x, y), and c' -> ['a', 'b (x, y)', 'c']  (commas inside brackets are kept)."""
    parts = re.split(r",\s*(?![^()]*\))", text.rstrip("."))
    return [re.sub(r"^and\s+", "", p.strip()) for p in parts if p.strip()]


def split_list_item(field: str, text: str, style: str) -> list[str]:
    """Turn one paragraph of a list section into the list items it contains."""
    text = re.sub(r"\.?\s*\(The source[^)]*\)\s*$", "", text)   # drop editor notes like '(The source sentence ends here.)'
    if NOT_LISTED.match(text):
        return []                                    # 'Not listed in the source.' is not an item
    if field == "learning_outcomes":
        if text.endswith(":"):
            return []                                # intro line: 'By the end ... will be able to:'
        m = _ABLE_TO.match(text)
        if m and style != "Compact":
            return split_commas(m.group(1))          # one-sentence form
    if field in COMMA_FIELDS and style != "Compact":
        return split_commas(text)                    # comma-separated paragraph
    return [text.rstrip(".")] if field == "learning_outcomes" else [text]


# ------------------------------------------------------------------ the Word catalog
def read_docx_blocks(path: Path) -> list[tuple[str, str]]:
    """Word file -> [(style, text)] using the document's own paragraph styles."""
    return [(p.style.name, p.text.strip()) for p in Document(str(path)).paragraphs]


_ARABIC = re.compile(r"[\u0600-\u06FF\uFB50-\uFDFF\uFE70-\uFEFF]+(?: [\u0600-\u06FF\uFB50-\uFDFF\uFE70-\uFEFF]+)*")


def fix_arabic(text: str) -> str:
    """PDFs store Arabic in visual order with presentation forms; return normal logical text."""
    return _ARABIC.sub(lambda m: unicodedata.normalize("NFKC", m.group(0))[::-1], text)


def join_wrapped(prev: str, nxt: str) -> str:
    """Join two wrapped lines: 'high-' + 'impact' -> 'high-impact', otherwise with one space."""
    return prev + nxt if prev.endswith("-") and nxt[:1].islower() else prev + " " + nxt


def read_pdf_blocks(path: Path) -> list[tuple[str, str]]:
    """PDF export of the same catalog -> the same [(style, text)] list the Word reader gives.

    Headings are told apart by font size, bullets by the small round marker the PDF draws at the
    left margin, and a wrapped line is joined to the line before it.
    """
    blocks = []                                      # [style, text, last_line_top] (mutable while joining)
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            markers = [c["top"] for c in page.curves if c["x0"] < 35]   # bullet dots
            prev = None                              # (kind, bottom) of the previous line on this page
            for line in page.extract_text_lines(return_chars=True):
                text = fix_arabic(re.sub(r"\s+", " ", line["text"]).strip())
                if not text:
                    continue
                size = round(line["chars"][0]["size"], 1)
                bold = "Bold" in line["chars"][0]["fontname"]
                is_bullet = any(abs(m - line["top"]) < 6 for m in markers)
                numbered = line["x0"] > 20 and re.match(r"\d+\.\s+", text)      # '1. item' lists have no dot marker
                if numbered:
                    text, is_bullet = text[numbered.end():], True
                if size >= 16:
                    style = "Heading 1"
                elif size >= 12 and bold:
                    style = "Heading 2"
                elif size >= 9.5 and bold:
                    style = "Heading 3"
                elif size >= 8.4 and bold and line["x0"] < 30:
                    style = "Heading 4"
                elif is_bullet:
                    style = "Compact"
                else:
                    style = None                     # continuation of the previous line, or a plain paragraph
                if style is None:
                    gap = line["top"] - prev[1] if prev else 99
                    if blocks and prev and prev[0] in ("Compact", "Body Text") and gap < 8 and blocks[-1][0] != "Heading 4":
                        blocks[-1][1] = join_wrapped(blocks[-1][1], text)   # wrapped line: join to the line above
                        prev = (prev[0], line["bottom"])
                        continue
                    style = "Body Text"
                blocks.append([style, text])
                prev = (style, line["bottom"])
    return [(s, t) for s, t in blocks]


def parse_catalog(path: Path) -> list[dict]:
    """Parse the catalog from a .docx or a .pdf (same result for the same content)."""
    path = Path(path)
    blocks = read_pdf_blocks(path) if path.suffix.lower() == ".pdf" else read_docx_blocks(path)
    return parse_catalog_blocks(blocks)


def parse_catalog_blocks(blocks: list[tuple[str, str]]) -> list[dict]:
    """One dict per course (each Heading 2 'AA-001: Title' block)."""
    courses, c, h3 = [], None, None
    for style, text in blocks:
        if style == "Heading 2":
            m = re.match(r"(AA-\d{3}):", text)
            c = {"course_id": m.group(1), "modules": [], "overview": [], "bio": []} if m else None
            if c:
                courses.append(c)
            h3 = None
            continue
        if c is None or not text:
            continue
        if style == "Heading 3":
            h3 = text
        elif style == "Heading 4":
            if h3 == "Curriculum":
                c["modules"].append({"title": text, "topics": []})
        elif h3 == "Course Facts":
            label, _, value = text.partition(":")
            if label in FACT_KEYS:
                c[FACT_KEYS[label]] = _val(value)
        elif h3 == "Overview":
            c["overview"].append(text)
        elif h3 == "Instructor Profile":
            c["bio"].append(text)
        elif h3 == "Curriculum":
            if not c["modules"]:
                c["modules"].append({"title": "Curriculum", "topics": []})
            c["modules"][-1]["topics"].append(text)
        elif h3 in LIST_SECTIONS:
            field = LIST_SECTIONS[h3]
            c.setdefault(field, []).extend(split_list_item(field, text, style))
    for c in courses:
        c["summary"] = " ".join(c.pop("overview"))
        c["bio"] = " ".join(c["bio"]) or None
        c["price_egp"] = parse_price(c.get("price_text"))
        c["duration_hours"] = parse_duration_hours(c.get("duration_text"))
        c["start_date"], c["end_date"] = parse_date_range(c.get("date_text"))
        c["people"] = parse_people(c.get("instructors_text"))
        c["accreditation"] = [a.strip() for a in
                              re.split(r",\s*(?![^()]*\))", c.get("accreditation_text") or "") if a.strip()]
    return courses


# ====================================================================== ITIDA portfolio (PDF)
# This PDF's font stores the f-ligatures as private-use characters; they decode to normal letters.
LIGATURES = {"\ue07b": "ff", "\ue07c": "ffi", "\ue07d": "ffl", "\ue07e": "fi", "\ue07f": "fl"}
LIG_CHARS = set(LIGATURES) | set("\ufb00\ufb01\ufb02\ufb03\ufb04")   # private-use ones + standard ligature characters
FIRST_COURSE_NUMBER = 12                      # Track 01 -> AA-012


def repair(text: str) -> str:
    for k, v in LIGATURES.items():
        text = text.replace(k, v)
    return unicodedata.normalize("NFKC", text)        # also turns U+FB01 'ﬁ' into 'fi'


def _norm(s: str) -> str:
    return re.sub(r"[^A-Z&]", "", s.upper())           # 'C U R R I C U L U M' -> 'CURRICULUM'


def _join(a: str, b: str) -> str:
    return a + b if a.endswith("-") and b[:1].islower() else f"{a} {b}"


def _page_lines(page):
    """[{top, bottom, words:[{text,x0,x1,bold}]}] with ligatures repaired; page header/footer removed."""
    # Do not ask for font attributes here: pdfplumber would split a word wherever the ligature glyph
    # uses a different font ("Certi" + "fi" + "cate"). Look the font up from the word's first character.
    font = {(round(c["x0"], 1), round(c["top"], 1)): (c["fontname"], c["size"]) for c in page.chars}
    words = []
    for w in sorted(page.extract_words(x_tolerance=1.5, keep_blank_chars=False), key=lambda w: (round(w["top"]), w["x0"])):
        name, size = font.get((round(w["x0"], 1), round(w["top"], 1)), ("", 8.0))
        words.append({**w, "fontname": name, "size": size})
    lines = []
    for w in words:
        item = {"text": repair(w["text"]), "x0": w["x0"], "x1": w["x1"], "size": w["size"],
                "bold": "Bold" in w["fontname"]}
        if lines and abs(lines[-1]["top"] - w["top"]) < 2.5:
            lines[-1]["words"].append(item)
            lines[-1]["bottom"] = max(lines[-1]["bottom"], w["bottom"])
        else:
            lines.append({"top": w["top"], "bottom": w["bottom"], "words": [item]})
    out = []
    for l in lines:
        l["words"].sort(key=lambda w: w["x0"])
        text = " ".join(w["text"] for w in l["words"])
        n = _norm(text)
        if n.startswith("ACADEMICTRAININGPROGRAMSPORTFOLIO") or n.startswith("ANDALUSIAACADEMYACADEMIC"):
            continue                                    # running header / footer
        l["text"] = text
        out.append(l)
    return out


def _col_text(lines, x_lo, x_hi):
    """Words of each line that fall in [x_lo, x_hi) -> list of (top, bottom, text, bold)."""
    res = []
    for l in lines:
        ws = [w for w in l["words"] if x_lo <= w["x0"] < x_hi]
        if ws:
            res.append((l["top"], l["bottom"], " ".join(w["text"] for w in ws), all(w["bold"] for w in ws), ws[0]["size"]))
    return res


def _items(col):
    """Group wrapped lines of one column into items. A line starts a new item when the vertical step
    from the previous line is larger than a normal wrapped line (about 1.45 x font size)."""
    items, cur, prev_top = [], "", None
    for top, bottom, text, _, size in col:
        new = prev_top is not None and (top - prev_top) > 1.7 * size
        if cur and new:
            items.append(cur)
            cur = text
        else:
            cur = _join(cur, text) if cur else text
        prev_top = top
    if cur:
        items.append(cur)
    return [re.sub(r"\s+[—-]\s+", ": ", i, count=1).strip() for i in items]


def _find(lines, key, start=0):
    for i in range(start, len(lines)):
        if _norm(lines[i]["text"]).startswith(key):
            return i
    return None


def _paragraph(lines):
    text = ""
    for l in lines:
        text = _join(text, l["text"]) if text else l["text"]
    return text.strip()


def parse_track(lines, extra_lines=None) -> dict:
    t_idx = next(i for i, l in enumerate(lines) if re.match(r"TRACK\d+ITIDAACCREDITED", _norm(l["text"]).replace("·", "")) or
                 (_norm(l["text"]).startswith("TRACK") and "ITIDA" in _norm(l["text"])))
    track = int(re.search(r"\d+", re.sub(r"\s", "", lines[t_idx]["text"])).group())
    title = lines[t_idx + 1]["text"].replace(" — ", ": ").strip()
    hours_m = next((m for m in (re.fullmatch(r"(\d+)\s*Hours", l["text"].strip(), re.I) or
                                re.search(r"(\d+)\s*Hours\s*$", l["text"], re.I)
                                for l in lines[t_idx + 1:t_idx + 3]) if m), None)
    title = re.sub(r"\s*\d+\s*Hours\s*$", "", title, flags=re.I).strip()
    first_body = next((n for n in range(t_idx + 2, len(lines)) if not re.fullmatch(r"\d+\s*Hours", lines[n]["text"].strip(), re.I)), t_idx + 2)

    i_mod = _find(lines, "CURRICULUMMODULES")
    i_det = _find(lines, "CURRICULUMDETAIL", i_mod)
    i_cap = _find(lines, "CAPSTONEOUTCOME", i_det)
    i_del = _find(lines, "PROGRAMDELIVERABLES", i_cap)
    i_car = _find(lines, "CAREEROUTCOME", i_del)
    intro = _paragraph(lines[first_body:i_mod])

    # right-hand column starts where the 2nd heading of the "CURRICULUM MODULES | TOOLS" line starts
    hdr = lines[i_mod]["words"]
    split = next(w["x0"] for w in hdr if w["x0"] > 250) - 6
    modules = [t for _, _, t, _, _ in _col_text(lines[i_mod + 1:i_det], 0, split)]
    tools_text = " ".join(t for _, _, t, _, _ in _col_text(lines[i_mod + 1:i_det], split, 9999))
    tools = [x.strip() for x in re.split(r"\s*·\s*", tools_text) if x.strip()]
    detail = _items(_col_text(lines[i_det + 1:i_cap], 0, split)) + _items(_col_text(lines[i_det + 1:i_cap], split, 9999))
    capstone = _paragraph(lines[i_cap + 1:i_del])

    end_del = i_car if i_car is not None else len(lines)
    body = lines[i_del + 1:end_del]
    k = next((n for n, l in enumerate(body) if re.match(r"(Junior|Graduates)\b", l["text"])), len(body))
    cards_lines, career_lines = body[:k], body[k:]
    if i_car is not None:
        career_lines = lines[i_car + 1:]
    cols = [_col_text(cards_lines, 0, split), _col_text(cards_lines, split, 9999)]
    cards = []
    for col in cols:
        cur = None
        group = []
        for _, _, text, bold, _ in col:
            if bold:
                cur = {"title": text, "desc": ""}
                group.append(cur)
            elif cur:
                cur["desc"] = _join(cur["desc"], text) if cur["desc"] else text
        cards.append(group)
    deliverables = []
    for a, b in zip(cards[0], cards[1]):                  # row by row: left card, then right card
        deliverables += [f"{a['title']}: {a['desc']}", f"{b['title']}: {b['desc']}"]
    career = _paragraph(career_lines)

    out = {"track": track, "title": title, "hours": int(hours_m.group(1)) if hours_m else None, "intro": intro,
           "modules": modules, "tools": tools, "detail": detail, "capstone": capstone,
           "deliverables": deliverables, "career": career, "capabilities": [], "focus": None}
    for extra in extra_lines or []:                         # the "curriculum map" page of a track
        out.update(_parse_map(extra, track))
    return out


def _parse_map(lines, track) -> dict:
    """Second page of a track: numbered curriculum map, graduate capabilities, program focus, career."""
    res = {}
    split = 300
    nums = []
    for col in (_col_text(lines, 0, split), _col_text(lines, split, 9999)):
        for _, _, text, _, _ in col:
            m = re.match(r"(\d{2})\s+(.+)", text)
            if m:
                nums.append((int(m.group(1)), m.group(2).strip()))
    if nums:
        res["map"] = [t for _, t in sorted(nums)]
    i_gc = _find(lines, "GRADUATECAPABILITIES")
    i_pf = _find(lines, "PROGRAMFOCUS")
    i_car = _find(lines, "CAREEROUTCOME")
    if i_gc is not None and i_pf is not None:
        sections = lines[i_gc + 1:i_pf]
        mid = 300
        caps = []
        for col in (_col_text(sections, 0, mid), _col_text(sections, mid, 9999)):
            cur = None
            for _, _, text, bold, _ in col:
                if bold:
                    cur = {"title": text, "desc": ""}
                    caps.append(cur)
                elif cur:
                    cur["desc"] = _join(cur["desc"], text) if cur["desc"] else text
        # reading order: row by row
        left = [c for c in caps][:len(caps) // 2]
        right = [c for c in caps][len(caps) // 2:]
        res["capabilities"] = [f"{c['title']}: {c['desc']}" for pair in zip(left, right) for c in pair]
    if i_pf is not None:
        res["focus"] = _paragraph(lines[i_pf + 1:i_car if i_car is not None else len(lines)])
    if i_car is not None:
        res["career"] = _paragraph(lines[i_car + 1:])
    return res


def parse_portfolio(path: Path, source_name: str = "portfolio_pdf") -> list[dict]:
    with pdfplumber.open(str(path)) as pdf:
        pages = [_page_lines(p) for p in pdf.pages]
    mains, maps = {}, {}
    for lines in pages:
        for l in lines[:6]:
            n = _norm(l["text"])
            if n.startswith("TRACK") and "ITIDA" in n and "ACCREDITED" in n:
                num = int(re.search(r"\d+", re.sub(r"\s", "", l["text"])).group())
                mains[num] = lines
            elif n.startswith("TRACK") and "CURRICULUMDETAIL" in n:
                num = int(re.search(r"\d+", re.sub(r"\s", "", l["text"])).group())
                maps.setdefault(num, []).append(lines)
    courses = []
    for num in sorted(mains):
        t = parse_track(mains[num], maps.get(num))
        topics = t.get("map") or t["detail"]
        courses.append({
            "course_id": f"AA-{FIRST_COURSE_NUMBER + num - 1:03d}",
            "title_en": f"{t['title']} (ITIDA Accredited Track {num:02d})",
            "source_doc": source_name, "department": None, "format": None, "venue": None,
            "duration_hours": t["hours"], "skill_level": None, "language": None, "prerequisites": [],
            "target_audience": [], "summary": " ".join(x for x in [t["intro"], t["focus"]] if x),
            "learning_outcomes": t["capabilities"],
            "modules": ([{"title": "Curriculum modules", "topics": t["modules"]}] if t["modules"] else []) +
                       [{"title": "Curriculum detail", "topics": topics}],
            "practical_components": [f"Capstone: {t['capstone']}"] if t["capstone"] else [],
            "instructor_ids": [], "accreditation": ["ITIDA (as stated in the portfolio)"],
            "accreditation_source": source_name, "career_outcomes": [t["career"]] if t["career"] else [],
            "tools": t["tools"], "deliverables": t["deliverables"], "notes": [],
        })
    return courses
