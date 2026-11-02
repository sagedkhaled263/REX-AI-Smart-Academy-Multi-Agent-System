"""Campaign -> PDF, using the SAME document template as Agents 3 and 4 (cover, logo, colours, footer, DRAFT
header). The campaign is converted into an Agent 4 `Document` made of Markdown sections and Agent 4's renderer
prints it, so the academy's look lives in one place.

Strategy text is Markdown written by the model. Message text is PLAIN text (hashtags, asterisks, line breaks
all mean something literal), so it is escaped line by line and its line breaks are kept. Agent 4's renderer
also disables raw HTML, so model text can never inject markup."""
from __future__ import annotations

import re
from pathlib import Path

from . import config
from .channels import get_spec
from .schemas import Campaign

DOC_TYPE = "marketing_campaign"

_MD_SPECIAL = re.compile(r"([\\`*_\[\]|<>#])")
_LIST_START = re.compile(r"^(\s*)(?:([-+])|(\d+)([.)]))(?=\s)")
_HEADING = re.compile(r"^#{1,6}[ \t]+", re.MULTILINE)
_BLANK_LINE = re.compile(r"\n\s*\n")

TEXT = {
    "en": {
        "type_name": "AI Marketing Campaign", "title": "Marketing campaign", "overview": "Campaign overview",
        "strategy": "Campaign strategy", "variation": "Variation", "item": "Item", "detail": "Detail",
        "course": "Course", "audience": "Target audience", "objective": "Objective", "platforms": "Platforms",
        "budget": "Budget", "offer": "Offer", "cta": "Call to action", "language": "Language", "status": "Status",
        "approved": "Approved", "draft": "Draft, not approved yet", "approved_on": "Approved on", "none": "None",
        "empty": "No content was produced for this part.", "attention": "Needs attention",
        "objectives": {"awareness": "Awareness", "leads": "Leads", "registrations": "Registrations"},
        "languages": {"en": "English", "ar": "Arabic"},
        "labels": {"SUBJECT": "Subject", "PREVIEW": "Preview text", "BODY": "Message", "HASHTAGS": "Hashtags",
                   "PRIMARY_TEXT": "Primary text", "HEADLINE": "Headline", "DESCRIPTION": "Description",
                   "CTA": "Call to action"},
    },
    # Arabic wording is our pick: have a native speaker at the academy read it once.
    "ar": {
        "type_name": "حملة تسويقية بالذكاء الاصطناعي", "title": "حملة تسويقية", "overview": "نظرة عامة على الحملة",
        "strategy": "استراتيجية الحملة", "variation": "النسخة", "item": "البند", "detail": "التفاصيل",
        "course": "الدورة", "audience": "الجمهور المستهدف", "objective": "الهدف", "platforms": "المنصات",
        "budget": "الميزانية", "offer": "العرض", "cta": "دعوة لاتخاذ إجراء", "language": "اللغة", "status": "الحالة",
        "approved": "معتمدة", "draft": "مسودة، لم تُعتمد بعد", "approved_on": "تاريخ الاعتماد", "none": "لا يوجد",
        "empty": "لم يتم إنتاج محتوى لهذا الجزء.", "attention": "يحتاج إلى مراجعة",
        "objectives": {"awareness": "الوعي", "leads": "العملاء المحتملون", "registrations": "التسجيلات"},
        "languages": {"en": "الإنجليزية", "ar": "العربية"},
        "labels": {"SUBJECT": "عنوان الرسالة", "PREVIEW": "نص المعاينة", "BODY": "الرسالة", "HASHTAGS": "الوسوم",
                   "PRIMARY_TEXT": "النص الأساسي", "HEADLINE": "العنوان", "DESCRIPTION": "الوصف",
                   "CTA": "دعوة لاتخاذ إجراء"},
    },
}


def _escape_line(line: str) -> str:
    """One line of plain text that Markdown will show literally."""
    line = _MD_SPECIAL.sub(r"\\\1", line)

    def marker(m: re.Match) -> str:                          # '- x' and '1. x' would start a list
        return f"{m[1]}\\{m[2]}" if m[2] else f"{m[1]}{m[3]}\\{m[4]}"
    return _LIST_START.sub(marker, line)


def _block(text: str) -> str:
    """Plain multi-line text -> Markdown that keeps paragraphs and single line breaks."""
    paragraphs = []
    for paragraph in _BLANK_LINE.split(text.strip()):
        lines = [_escape_line(line.strip()) for line in paragraph.splitlines() if line.strip()]
        if lines:
            paragraphs.append("  \n".join(lines))              # two spaces + newline = a hard line break
    return "\n\n".join(paragraphs)


def _cell(value: object) -> str:
    return _MD_SPECIAL.sub(r"\\\1", " ".join(str(value).split()))


def _table(header: list[str], rows: list[list[object]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def _attention(t: dict, warnings: list[str]) -> str:
    """Draft PDFs only: what still blocks approval, printed under the text it belongs to."""
    return "\n\n" + "\n".join(f"> **{t['attention']}:** {_cell(w)}" for w in warnings) if warnings else ""


def _overview(campaign: Campaign, t: dict, approved: bool, approved_at: str) -> str:
    b, c = campaign.brief, campaign.course
    lang = b.language
    rows = [[t["course"], c.title], [t["audience"], b.audience], [t["objective"], t["objectives"][b.objective.value]],
            [t["platforms"], ", ".join(get_spec(ch.value).name[lang] for ch in b.channels)],
            [t["budget"], f"{b.budget:,} {b.currency}" if b.budget else t["none"]],
            [t["offer"], b.offer or t["none"]], [t["cta"], b.cta or t["none"]],
            [t["language"], t["languages"][lang]],
            [t["status"], t["approved"] if approved else t["draft"]]]
    if approved and approved_at:
        rows.append([t["approved_on"], approved_at])
    return _table([t["item"], t["detail"]], rows)


def _strategy(campaign: Campaign, t: dict, approved: bool) -> str:
    text = _HEADING.sub("### ", campaign.strategy.text.strip())       # model headings sit below the section heading
    body = text or t["empty"]
    return body + ("" if approved else _attention(t, campaign.strategy.warnings))


def _channel(content, campaign: Campaign, t: dict, approved: bool) -> str:
    spec = get_spec(content.channel)
    chunks = []
    if not approved:
        chunks.append(_attention(t, content.warnings).strip())
    for i, variation in enumerate(content.variations, 1):
        parts = [f"**{t['variation']} {i}**"]
        for part in spec.parts:
            text = variation.parts.get(part.label, "").strip()
            if text:
                parts.append(f"*{t['labels'][part.label]}*\n\n{_block(text)}")
        if not approved:
            parts.append(_attention(t, variation.warnings).strip())
        chunks.append("\n\n".join(p for p in parts if p))
    return "\n\n".join(c for c in chunks if c) or t["empty"]


def to_document(campaign: Campaign, approved: bool, approved_at: str = ""):
    """The campaign as an Agent 4 Document: overview, strategy, then every channel in campaign order."""
    from src.agent4.schemas import Document, Section          # lazy: keeps the two agents loosely coupled

    lang = campaign.brief.language
    t = TEXT[lang]
    sections = [Section(key="overview", heading=t["overview"], body=_overview(campaign, t, approved, approved_at),
                        origin="code"),
                Section(key="strategy", heading=t["strategy"], body=_strategy(campaign, t, approved), origin="edited")]
    sections += [Section(key=c.channel, heading=get_spec(c.channel).name[lang],
                         body=_channel(c, campaign, t, approved), origin="edited") for c in campaign.channels]
    return Document(title=f"{t['title']}: {campaign.course.title}", type_name=t["type_name"],
                    course_title=campaign.course.title, doc_type=DOC_TYPE, language=lang, sections=sections)


def export_pdf(campaign: Campaign, approved: bool, out_dir: Path | None = None, approved_at: str = "") -> str:
    """Write the PDF and return its path. A draft (approved=False) carries the DRAFT header and lists warnings."""
    from src.agent4 import render      # lazy: imports WeasyPrint's module chain only when a PDF is made

    return render.export_pdf(to_document(campaign, approved, approved_at), approved=approved,
                             out_dir=Path(out_dir) if out_dir else config.OUTPUT_DIR)