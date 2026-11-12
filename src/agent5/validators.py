"""The rules that decide whether generated marketing text may be used. Pure functions, no LLM, no network.

'LLM proposes, code disposes': the model writes, these checks judge. Every function returns a list of
problems (an empty list means the text passed). The messages are written so they can be fed straight back to
the model on a retry AND shown to the user when a piece still fails.

What is checked (the first four are what protect the academy from false claims):
  1. Facts      numbers must come from the course facts or from what the user typed; no invented dates
  2. Claims     no guarantees, free/discount, accreditation, certificates, jobs, urgency or superlatives
                unless the user's own offer/CTA says so
  3. Contacts   no links, emails or phone numbers the user did not provide
  4. Channels   no mention of platforms the user did not choose
  5. Form       required parts, length limits, hashtags, placeholders, language, CTA word for word
Known limit: numbers written as WORDS ("six weeks") are not caught; only digits are."""
from __future__ import annotations

import re

from .channels import ChannelSpec
from .schemas import Brief, CourseFacts

STRATEGY_MIN_CHARS, STRATEGY_MAX_CHARS = 300, 3000     # our picks: long enough to be useful, short enough to read
MAX_HASHTAGS = 5                                       # our pick
_ARABIC_MIN_SHARE, _ENGLISH_MAX_ARABIC_SHARE = 0.5, 0.2
_LANGUAGE_CHECK_MIN_LETTERS = 20                       # short parts (a CTA, a course title) prove nothing


# ------------------------------------------------------------------ text normalisation
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
_ARABIC_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"})
_MARKS = re.compile("[\u064B-\u0652\u0640]")           # Arabic diacritics and tatweel


def fold(text: str) -> str:
    """For MATCHING only: lower-case, Arabic digits to ASCII, Arabic letter variants unified, one-space gaps."""
    text = _MARKS.sub("", text.translate(_DIGITS)).translate(_ARABIC_FOLD).casefold()
    return " ".join(text.split())


def _p(pattern: str) -> re.Pattern:
    return re.compile(fold(pattern), re.IGNORECASE)    # patterns are folded too, so Arabic spellings match


# ------------------------------------------------------------------ 2. claims the academy cannot back up
# (pattern, message). A match is allowed when the same words appear in the user's own offer/CTA, the course
# title or the framework name.
_CLAIMS: list[tuple[re.Pattern, str]] = [(_p(p), m) for p, m in [
    (r"\bguarantee[sd]?\b|ضمان|مضمون|نضمن", "Do not promise guaranteed results."),
    (r"\bjob (?:offer|placement)s?\b|\bget (?:a|your|the) (?:dream )?job\b|فرص[ةه] عمل مضمون|ستحصل على وظيف",
     "Do not promise jobs or job offers."),
    (r"\brisk[- ]free\b|\bno risk\b|بدون مخاطر", "Do not say there is no risk."),
    (r"\bfree\b|\bat no cost\b|مجان", "Do not say the course is free unless your offer says so."),
    (r"\bdiscounts?\b|\bpromo(?:tion)? code\b|\bspecial offer\b|\d+\s*% off\b|خصم|تخفيض|عرض خاص",
     "Do not mention discounts or special offers unless your offer says so."),
    (r"\bcertificat(?:e|es|ion|ed)\b|\bdiploma\b|\bcredentials?\b|شهاد[ةه]|دبلوم",
     "Do not promise a certificate or diploma unless your offer says so."),
    (r"accredit|\bendorse|\bapproved by\b|\brecogni[sz]ed by\b|\bofficial partner|معتمد|اعتماد (?:رسمي|دولي)",
     "Do not claim accreditation, endorsement or recognition. Say 'aligned with' a framework instead."),
    (r"\bnumber one\b|#1\b|\bworld[- ]class\b|\btop[- ]rated\b|\b(?:is|are|be) the best\b|"
     r"\bthe best (?:course|training|program|programme|academy|choice|way|in)\b|"
     r"\bbest (?:course|training|program|programme|academy|in)\b|افضل (?:دور[ةه]|كورس|برنامج|اكاديمي)",
     "Do not use unproven superlatives such as 'the best' or 'number one'."),
    (r"\bhurry\b|\blast chance\b|\blimited (?:seats|time|spots|places|offer|availability)\b|"
     r"\bonly \d+ (?:seats|spots|places)\b|\bdon'?t miss\b|\bact now\b|\bbefore it'?s too late\b|"
     r"\bwhile (?:seats|spots) last\b|\btoday only\b|\bends? soon\b|\bfinal call\b|\bfew (?:seats|spots|places)\b|"
     r"\bfilling (?:up )?fast\b|\bselling out\b|مقاعد محدود|عدد محدود|لفتر[ةه] محدود|فرص[ةه] اخير|لا تفوت|"
     r"لا تضيع|سارع|ينتهي قريب|اخر فرص|المقاعد تنفد|اماكن محدود|قبل فوات الاوان",
     "Do not invent urgency or scarcity (limited seats, deadlines) unless your offer says so."),
]]

# ------------------------------------------------------------------ 3. contacts
_URL = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_DOMAIN = re.compile(r"\b[\w-]+\.(?:com|org|net|edu|io|co|info|eg|sa|ae)\b", re.IGNORECASE)

# ------------------------------------------------------------------ dates (digits are covered by the number rule)
_DATE_WORDS = _p(r"\b(?:january|february|march|april|june|july|august|september|october|november|december)\b|"
                 r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|"
                 r"يناير|فبراير|مارس|ابريل|مايو|يونيو|يوليو|اغسطس|سبتمبر|اكتوبر|نوفمبر|ديسمبر|"
                 r"كانون|شباط|اذار|نيسان|ايار|حزيران|تموز|ايلول|تشرين|"
                 r"الاحد|الاثنين|الثلاثاء|الاربعاء|الخميس|الجمعه|السبت")
# NOTE: 'may' is left out on purpose (it is also a common English verb).

# ------------------------------------------------------------------ 4. platforms
_PLATFORMS: dict[str, re.Pattern] = {k: _p(v) for k, v in {
    "facebook": r"facebook|فيسبوك|فيس بوك",
    "instagram": r"instagram|انستجرام|انستغرام|إنستغرام",
    "linkedin": r"linkedin|لينكد ?(?:إن|ان|اين)",
    "whatsapp": r"whatsapp|واتساب|واتس ?اب",
    "email": r"\be-?mail\b|newsletter|البريد الالكتروني|نشر[ةه] بريدي",
    "tiktok": r"tiktok|تيك ?توك",
    "twitter": r"twitter|تويتر",
    "youtube": r"youtube|يوتيوب",
    "snapchat": r"snapchat|سناب ?شات",
    "telegram": r"telegram|تيليجرام|تيليغرام",
    "sms": r"\bsms\b|رسائل نصي",
}.items()}
_CHANNEL_PLATFORMS = {"social_caption": {"facebook", "instagram", "linkedin"}, "ad_copy": {"facebook", "instagram"},
                      "linkedin_post": {"linkedin"}, "email": {"email"}, "whatsapp": {"whatsapp"}}

# ------------------------------------------------------------------ 5. form
_PLACEHOLDER = re.compile(r"\[[^\]]*\]|\{[^}]*\}|<[^>]*>|\bTBD\b|\bX{3,}\b|lorem ipsum", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_PERCENT = re.compile(r"\d+(?:\.\d+)?\s*%")
_LIST_MARKER = re.compile(r"(?m)^\s*\d+[.)]\s")
# Campaign timing words in a STRATEGY ('Week 1-2', 'for 2 weeks') are advice, not course facts.
_TIMING = _p(r"\b(?:weeks?|days?|months?|phases?|stages?|steps?)\s*\d+(?:\s*(?:-|–|—|/|to|and)\s*\d+)?|"
             r"\b\d+(?:\s*(?:-|–|—|/|to)\s*\d+)?\s*(?:weeks?|days?|months?)\b|"
             r"(?:الاسبوع|اسبوع|الاسابيع|يوم|الشهر|شهر|المرحل[ةه]|الخطو[ةه])\s*\d+(?:\s*(?:-|–|—|/|الي|و)\s*\d+)?|"
             r"\d+(?:\s*(?:-|–|—|/|الي)\s*\d+)?\s*(?:اسابيع|اسبوع|ايام|يوم|اشهر|شهر)")
# In a STRATEGY, 'variation 1 and 2', 'message 2' or 'option 3' point at the content, they are not facts.
_REFERENCE = _p(r"\b(?:variations?|variants?|options?|versions?|messages?|emails?|posts?|captions?|headlines?)\s*\d+"
                r"(?:\s*(?:-|–|—|/|,|and|or|&)\s*\d+)*|"
                r"(?:النسخ[ةه]|النسخ|الخيار|الرسال[ةه]|المنشور|العنوان)\s*\d+(?:\s*(?:-|–|—|/|،|و|او)\s*\d+)*")
_ARABIC_LETTER = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")


def _unknown_numbers(text: str, allowed: set[str]) -> list[str]:
    """Numbers in `text` that are not allowed. '5,000' and '5000' count as the same number."""
    return sorted({t for t in _NUMBER.findall(text) if t not in allowed and t.replace(",", "") not in allowed})


def _numbers(text: str) -> set[str]:
    found: set[str] = set()
    for token in _NUMBER.findall(fold(text)):
        found.add(token)
        found.add(token.replace(",", ""))       # '5,000' and '5000' are the same number
    return found


class _Context:
    """What the text is allowed to say, worked out once per brief + course."""

    def __init__(self, brief: Brief, course: CourseFacts):
        self.brief, self.course = brief, course
        user = " ".join(x for x in (brief.offer, brief.cta) if x)
        names = " ".join(x for x in (course.title, course.framework) if x)
        facts = " ".join([names, course.audience, course.capstone, brief.audience, *course.outcomes,
                          *course.module_titles])
        self.user_text = fold(user)                               # words the user chose to put in the campaign
        self.claims_ok = fold(user + " " + names)                 # a claim phrase is allowed if it appears here
        self.facts_text = fold(user + " " + facts)                # platform names/contacts the facts already contain
        self.numbers = _numbers(user + " " + facts) | {str(course.total_hours), str(len(course.module_titles))}
        self.budget_numbers = ({str(brief.budget), f"{brief.budget:,}"} if brief.budget else set())
        self.platforms = set().union(*(_CHANNEL_PLATFORMS[c.value] for c in brief.channels))


def _share_arabic(text: str) -> tuple[float, int]:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0, 0
    return sum(1 for c in letters if _ARABIC_LETTER.match(c)) / len(letters), len(letters)


def _unique(problems: list[str]) -> list[str]:
    return list(dict.fromkeys(problems))


def _check_text(label: str, text: str, ctx: _Context, *, strategy: bool = False) -> list[str]:
    """Rules that apply to every piece of generated text."""
    problems: list[str] = []
    if strategy:
        text = _LIST_MARKER.sub(" ", text.translate(_DIGITS))    # '1. Goal' numbering is not a fact; do it before
    shown = fold(text)                                           # fold() joins lines, so markers could not be found

    # 1. facts: numbers and dates
    scan = shown
    allowed = set(ctx.numbers)
    if strategy:
        scan = _REFERENCE.sub(" ", _TIMING.sub(" ", scan))
        if ctx.brief.budget:
            scan = _PERCENT.sub(" ", scan)                # a budget split such as '60%' is advice
            allowed |= ctx.budget_numbers
    bad = _unknown_numbers(scan, allowed)
    if bad:
        problems.append(f"{label}: the number(s) {', '.join(bad)} are not in the course facts or in what you "
                        "wrote. Remove them or use only numbers from the course facts.")
    for m in _DATE_WORDS.finditer(shown):
        if m.group(0) not in ctx.user_text:
            problems.append(f"{label}: do not mention dates or weekdays ('{m.group(0)}') unless your offer says so.")

    # 2. claims
    for pattern, message in _CLAIMS:
        for m in pattern.finditer(shown):
            if m.group(0) not in ctx.claims_ok:
                problems.append(f"{label}: {message} (found '{m.group(0)}')")

    # 3. contacts
    for pattern in (_URL, _EMAIL, _DOMAIN):
        for m in pattern.finditer(text):
            if fold(m.group(0)).rstrip(".,)") not in ctx.user_text:
                problems.append(f"{label}: do not include links or contact details ('{m.group(0)}') "
                                "unless you provided them.")

    # 4. platforms
    for name, pattern in _PLATFORMS.items():
        if name not in ctx.platforms and pattern.search(shown) and not pattern.search(ctx.facts_text):
            problems.append(f"{label}: do not mention {name.title()}; it is not one of the chosen channels.")

    # 5. placeholders
    for m in _PLACEHOLDER.finditer(text):
        problems.append(f"{label}: remove the placeholder '{m.group(0)}'. Write the final text.")
    return problems


def _check_language(label: str, text: str, language: str) -> list[str]:
    share, letters = _share_arabic(text)
    if letters < _LANGUAGE_CHECK_MIN_LETTERS:
        return []
    if language == "ar" and share < _ARABIC_MIN_SHARE:
        return [f"{label}: write this in Arabic."]
    if language == "en" and share > _ENGLISH_MAX_ARABIC_SHARE:
        return [f"{label}: write this in English."]
    return []


def check_parts(spec: ChannelSpec, parts: dict[str, str], brief: Brief, course: CourseFacts) -> list[str]:
    """Problems with ONE variation of a channel (its labelled parts, e.g. SUBJECT / PREVIEW / BODY)."""
    ctx = _Context(brief, course)
    problems: list[str] = []
    known = {p.label: p for p in spec.parts}
    for label in parts:
        if label not in known:
            problems.append(f"Unexpected part '{label}'. Use only: {', '.join(spec.labels)}.")
    for part in spec.parts:
        text = (parts.get(part.label) or "").strip()
        if not text:
            if part.required:
                problems.append(f"{part.label}: missing. Every variation needs a {part.label}.")
            continue
        if len(text) > part.max_chars:
            problems.append(f"{part.label}: {len(text)} characters; the limit is {part.max_chars}. Shorten it.")
        problems += _check_text(part.label, text, ctx)
        problems += _check_language(part.label, text, brief.language)
        if part.label == "HASHTAGS":
            tags = text.split()
            if len(tags) > MAX_HASHTAGS or any(not t.startswith("#") or len(t) < 2 for t in tags):
                problems.append(f"HASHTAGS: write at most {MAX_HASHTAGS} hashtags, each starting with # and "
                                "separated by spaces.")
    if spec.cta_in_body and brief.cta:
        if fold(brief.cta) not in fold(parts.get("BODY", "")):
            problems.append(f"BODY: it must contain the call to action exactly as written: \"{brief.cta}\".")
    return _unique(problems)


def check_variations(spec: ChannelSpec, variations: list[dict[str, str]]) -> list[str]:
    """Problems with the SET of variations for one channel: the right count, and genuinely different."""
    problems: list[str] = []
    if len(variations) != spec.variations:
        problems.append(f"Write exactly {spec.variations} variations; there are {len(variations)}.")
    seen: dict[str, int] = {}
    for i, parts in enumerate(variations, 1):
        key = fold(" | ".join(parts.get(label, "") for label in spec.labels))
        if key in seen:
            problems.append(f"Variation {i} repeats variation {seen[key]}. Each variation must be different.")
        seen.setdefault(key, i)
    return problems


def check_strategy(text: str, brief: Brief, course: CourseFacts) -> list[str]:
    """Problems with the campaign strategy. Differences from a content piece: timing advice ('Week 1-2', 'for
    2 weeks') is allowed, and percentages of the budget are allowed when the user gave a budget."""
    ctx = _Context(brief, course)
    text = text.strip()
    problems: list[str] = []
    if len(text) < STRATEGY_MIN_CHARS:
        problems.append(f"STRATEGY: too short ({len(text)} characters). Write at least {STRATEGY_MIN_CHARS}.")
    if len(text) > STRATEGY_MAX_CHARS:
        problems.append(f"STRATEGY: too long ({len(text)} characters). Keep it under {STRATEGY_MAX_CHARS}.")
    problems += _check_text("STRATEGY", text, ctx, strategy=True)
    problems += _check_language("STRATEGY", text, brief.language)
    return _unique(problems)