"""Step 0 of the offline pipeline: turn the parsed documents (parse.py) into the data files.

  python -m src.agent1.offline_indexing.ingest            dry run: shows what would change
  python -m src.agent1.offline_indexing.ingest --apply    overwrites the files below
  add  --source <path>  to force one file; otherwise the Word or PDF catalog modified last is used
then:
  python -m src.agent1.offline_indexing.build

Reads : data/sources/Word/Andalusia_Academy_Course_Catalog.docx  or  data/sources/PDF/Andalusia_Academy_Course_Catalog.pdf
        data/JSON/overrides.json       team-entered values the documents do not contain (also fees for the portfolio tracks)
        data/sources/PDF/*Portfolio*.pdf   the ITIDA portfolio: tracks 01-05 become AA-012 ... AA-016
Writes: data/JSON/courses.json, instructors.json, pricing_promotions.json, data/schedules.csv

Rule: the document always wins. An override only fills a value the document leaves empty.
"""
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

from .load import DATA_DIR
from .parse import parse_catalog, parse_portfolio, parse_skill_level

CATALOG_DOCX = DATA_DIR / "sources" / "Word" / "Andalusia_Academy_Course_Catalog.docx"
CATALOG_PDF = DATA_DIR / "sources" / "PDF" / "Andalusia_Academy_Course_Catalog.pdf"
OVERRIDES = DATA_DIR / "JSON" / "overrides.json"
PORTFOLIO_PDF = "Emailing_Andalusia_Academy_Portfolio.pdf"   # name recorded in courses.json meta
PORTFOLIO_GLOB = "*Portfolio*.pdf"                             # looked up in data/sources/PDF/


# ------------------------------------------------------------------ build the data files
def build_outputs(parsed, overrides, existing_ids, source_name, update_date, portfolio=()) -> dict:
    ov_courses = overrides.get("courses", {})
    ov_people = overrides.get("instructors", {})
    ov_sched = overrides.get("schedule_notes", {})
    people, courses, prices, schedules = {}, [], [], []
    used_ids = set(existing_ids.values())

    def instructor_id(name):
        if name in existing_ids:                     # keep IDs stable between runs
            return existing_ids[name]
        n = 1
        while f"I{n:02d}" in used_ids:
            n += 1
        used_ids.add(f"I{n:02d}")
        return f"I{n:02d}"

    for c in parsed:
        cid, ids = c["course_id"], []
        for p in c["people"]:
            if "andalusia instructors" in p["name"].lower() or "no individual names" in p["name"].lower():
                continue                             # a group, not a person: stays a note
            inst = people.setdefault(p["name"], {
                "instructor_id": instructor_id(p["name"]), "name": p["name"],
                "title": p["title"], "bio": None, "course_ids": []})
            inst["course_ids"].append(cid)
            ids.append(inst["instructor_id"])
        if len(c["people"]) == 1 and c["bio"] and ids:
            people[c["people"][0]["name"]]["bio"] = c["bio"]
        department = re.sub(r"\s*\(.*\)$", "", c.get("department") or "") or None   # drop '(the source lists ...)'
        course = {
            "course_id": cid, "title_en": c["title_en"], "source_doc": source_name,
            "department": department, "format": c.get("format"), "venue": c.get("venue"),
            "duration_hours": c["duration_hours"], "skill_level": parse_skill_level(c.get("skill_level")),
            "language": c.get("language"),
            "prerequisites": [x for x in [c.get("prerequisites_text")] if x],
            "target_audience": c.get("target_audience", []), "summary": c["summary"],
            "learning_outcomes": c.get("learning_outcomes", []), "modules": c["modules"],
            "practical_components": c.get("practical_components", []), "instructor_ids": ids,
            "accreditation": c["accreditation"], "accreditation_source": source_name,
            "career_outcomes": c.get("career_outcomes", []),
            "tools": c.get("tools", []), "deliverables": [], "notes": [],
        }
        for k, v in ov_courses.get(cid, {}).items():  # fill only what the document leaves empty
            if course.get(k) in (None, [], ""):
                course[k] = v
        courses.append(course)
        if c["price_egp"] is not None:
            prices.append({"course_id": cid, "title_en": c["title_en"], "fee": c["price_egp"]})
        if c.get("date_text"):
            schedules.append({
                "schedule_id": f"S{len(schedules) + 1:03d}", "course_id": cid, "date_text": c["date_text"],
                "start_date": c["start_date"].isoformat() if c["start_date"] else "",
                "end_date": c["end_date"].isoformat() if c["end_date"] else "",
                "notes": ov_sched.get(cid, "")})

    in_doc = {c["course_id"] for c in courses}
    for c in portfolio:                              # tracks parsed from the portfolio PDF
        if c["course_id"] in in_doc:
            continue
        for k, v in ov_courses.get(c["course_id"], {}).items():   # fill only what the PDF does not state
            if c.get(k) in (None, [], ""):
                c[k] = v
        courses.append(c)
        in_doc.add(c["course_id"])
    priced = {p["course_id"] for p in prices}
    for c in courses:                                # fees the documents do not state come from overrides.json
        fee = overrides.get("prices", {}).get(c["course_id"])
        if fee is not None and c["course_id"] not in priced:
            prices.append({"course_id": c["course_id"], "title_en": c["title_en"], "fee": fee})

    for name, extras in ov_people.items():           # bio / notes entered by the team
        if name in people:
            for k, v in extras.items():
                if people[name].get(k) in (None, [], ""):
                    people[name][k] = v
    instructors = {"update_date": update_date, "source": source_name, "instructors": list(people.values())}
    if overrides.get("unnamed_instructors"):
        instructors["unnamed"] = overrides["unnamed_instructors"]

    sources = [source_name] + ([PORTFOLIO_PDF] if portfolio else [])
    return {
        "courses": {"meta": {"academy": "Andalusia Health Academy", "sources": sources,
                             "update_date": update_date,
                             "notes": ["Generated by ingest.py from the course catalog (Word or PDF).",
                                       "Values the documents do not state come from overrides.json; "
                                       "the ITIDA tracks come from the portfolio PDF."]},
                    "courses": courses},
        "instructors": instructors,
        "pricing": {"currency": "EGP", "update_date": update_date, "source": source_name,
                    "prices": prices, "promotions": [], "payment_options": [],
                    "notes": ["The documents state no discounts, promotions, installment plans or refund terms. "
                              "The chatbot must not quote any.",
                              "It is not stated whether fees include taxes, materials or certificates."]},
        "schedules": schedules,
    }


def _diff(old: dict, new: dict) -> list[str]:
    old_by = {c["course_id"]: c for c in old.get("courses", [])}
    lines = []
    for c in new["courses"]:
        o = old_by.get(c["course_id"])
        if o is None:
            lines.append(f"+ new course {c['course_id']} {c['title_en']}")
            continue
        lines += [f"~ {c['course_id']}.{k}: {json.dumps(o.get(k), ensure_ascii=False)[:60]} -> "
                  f"{json.dumps(c[k], ensure_ascii=False)[:60]}" for k in c if c[k] != o.get(k)]
    new_ids = {c["course_id"] for c in new["courses"]}
    lines += [f"- removed course {cid}" for cid in old_by if cid not in new_ids]
    return lines


def _read(path: Path, default):
    return json.loads(path.read_text("utf-8")) if path.exists() else default


def pick_catalog(argv) -> Path:
    """--source <file> wins; otherwise the catalog file (Word or PDF) that was modified last."""
    if "--source" in argv:
        return Path(argv[argv.index("--source") + 1])
    existing = [p for p in (CATALOG_DOCX, CATALOG_PDF) if p.exists()]
    if not existing:
        sys.exit(f"No catalog found. Put the file at {CATALOG_DOCX} or {CATALOG_PDF}")
    return max(existing, key=lambda p: p.stat().st_mtime)


def main():
    apply = "--apply" in sys.argv
    catalog = pick_catalog(sys.argv)
    print("source:", catalog.name)
    json_dir = DATA_DIR / "JSON"
    old_instructors = _read(json_dir / "instructors.json", {}).get("instructors", [])
    existing_ids = {i["name"]: i["instructor_id"] for i in old_instructors}
    pdf_files = sorted((DATA_DIR / "sources" / "PDF").glob(PORTFOLIO_GLOB))
    portfolio = parse_portfolio(pdf_files[0]) if pdf_files else []
    print("portfolio:", pdf_files[0].name if pdf_files else "NOT FOUND: AA-012..AA-016 will be missing",
          f"| {len(portfolio)} tracks")
    out = build_outputs(parse_catalog(catalog), _read(OVERRIDES, {}),
                        existing_ids, catalog.name, date.today().isoformat(), portfolio)
    changes = _diff(_read(json_dir / "courses.json", {}), out["courses"])
    print(f"{len(out['courses']['courses'])} courses | {len(out['instructors']['instructors'])} instructors | "
          f"{len(out['pricing']['prices'])} prices | {len(out['schedules'])} schedules")
    print("\n".join(changes) or "no changes to courses.json")
    if not apply:
        print("\n(dry run: nothing written. Add --apply to write the files.)")
        return
    dump = lambda name, obj: (json_dir / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2), "utf-8")
    dump("courses.json", out["courses"])
    dump("instructors.json", out["instructors"])
    dump("pricing_promotions.json", out["pricing"])
    with open(DATA_DIR / "schedules.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["schedule_id", "course_id", "date_text", "start_date", "end_date", "notes"])
        w.writeheader()
        w.writerows(out["schedules"])
    print("written. Now run: python -m src.agent1.offline_indexing.build")


if __name__ == "__main__":
    main()
