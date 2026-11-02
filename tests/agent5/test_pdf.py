import re
import subprocess

from src.agent4 import render
from src.agent5 import pdf_export
from src.agent5.schemas import Campaign, ChannelContent, Strategy, Variation
from tests.agent5.helpers import COURSE, STRATEGY, WA_GOOD, brief


def campaign(language="en", **kw) -> Campaign:
    wa = [Variation(parts={"BODY": t}) for t in WA_GOOD]
    return Campaign(brief=brief(language=language, **kw), course=COURSE, strategy=Strategy(text=STRATEGY),
                    channels=[ChannelContent(channel="whatsapp", variations=wa)])


def pdf_text(path) -> str:
    return subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True).stdout


def test_an_approved_campaign_uses_the_agent4_template_and_has_no_draft_marks(tmp_path):
    path = pdf_export.export_pdf(campaign(budget=5000, offer="Seats this month"), approved=True, out_dir=tmp_path,
                                 approved_at="2026-11-02T10:00:00+00:00")
    text = pdf_text(path)
    assert path.endswith(".pdf") and "_DRAFT" not in path and path.split("/")[-1].startswith("marketing_campaign_en_")
    for needle in ["ANDALUSIA ACADEMY", "AI Marketing Campaign", "Medical Coding Basics", "Campaign overview",
                   "Campaign strategy", "WhatsApp promotional message", "Variation 1", "Variation 3", "5,000 EGP",
                   "Seats this month", "Approved on", "2026-11-02T10:00:00+00:00", WA_GOOD[0], "Page 1 of"]:
        assert needle in text, needle
    assert "DRAFT" not in text and "Needs attention" not in text


def test_a_draft_is_marked_and_lists_what_still_blocks_approval(tmp_path):
    c = campaign()
    c.strategy.warnings = ["Strategy: invented number"]
    c.channels[0].warnings = ["exactly 3 variations"]
    c.channels[0].variations[1].warnings = ["BODY: promises a job"]
    path = pdf_export.export_pdf(c, approved=False, out_dir=tmp_path)
    text = pdf_text(path)
    assert path.endswith("_DRAFT.pdf") and "DRAFT - not approved" in text and "Draft, not approved yet" in text
    for needle in ["Needs attention: Strategy: invented number", "Needs attention: exactly 3 variations",
                   "Needs attention: BODY: promises a job"]:
        assert needle in text, needle


def test_message_text_is_shown_literally_with_its_line_breaks(tmp_path):
    tricky = "Line one *bold* and _under_ | pipe\n- not a bullet\n1. not a list\n#nursing #coding\n\nSecond <b>tag</b> &amp; more"
    c = campaign()
    c.channels[0].variations[0].parts["BODY"] = tricky
    text = pdf_text(pdf_export.export_pdf(c, approved=True, out_dir=tmp_path))
    for literal in ["*bold*", "_under_", "| pipe", "- not a bullet", "1. not a list", "#nursing #coding", "<b>tag</b>"]:
        assert literal in text, literal
    assert re.search(r"Line one .*pipe\s*\n\s*- not a bullet\s*\n\s*1\. not a list\s*\n\s*#nursing", text)
    assert text.index("#nursing") < text.index("Second")


def test_strategy_headings_are_demoted_below_the_section_heading():
    doc = pdf_export.to_document(campaign(), approved=True)
    strategy = next(s for s in doc.sections if s.key == "strategy")
    assert "### Goal" in strategy.body and not re.search(r"^#{1,2} ", strategy.body, re.M)
    assert "<h3" in render.render_html(doc, True)


def test_sections_follow_the_campaign_order_and_hold_the_overview_facts():
    c = campaign(budget=800, currency="usd", cta="Register today", channels=["whatsapp", "email"])
    c.channels.append(ChannelContent(channel="headlines", variations=[Variation(parts={"HEADLINE": "Start coding"})]))
    doc = pdf_export.to_document(c, approved=False)
    assert [s.key for s in doc.sections] == ["overview", "strategy", "whatsapp", "headlines"]
    overview = doc.sections[0].body
    assert "| Budget | 800 USD |" in overview and "| Call to action | Register today |" in overview
    assert "WhatsApp promotional message, Email marketing content" in overview and "Approved on" not in overview
    assert doc.title == "Marketing campaign: Medical Coding Basics" and doc.language == "en"


def test_missing_content_is_said_plainly_not_left_blank():
    c = campaign()
    c.channels[0].variations = []
    c.strategy.text = ""
    doc = pdf_export.to_document(c, approved=False)
    assert all("No content was produced for this part." in s.body for s in doc.sections[1:])


def test_an_arabic_campaign_gets_an_arabic_document(tmp_path):
    c = campaign("ar", channels=["whatsapp"])
    c.channels[0].variations[0].parts["BODY"] = "تعلم الترميز الطبي في ٣٠ ساعة"
    doc = pdf_export.to_document(c, approved=True)
    assert doc.language == "ar" and [s.heading for s in doc.sections][:2] == ["نظرة عامة على الحملة", "استراتيجية الحملة"]
    assert doc.sections[2].heading == "رسالة واتساب ترويجية" and "**النسخة 1**" in doc.sections[2].body
    assert 'dir="rtl"' in render.render_html(doc, True)
    text = pdf_text(pdf_export.export_pdf(c, approved=True, out_dir=tmp_path))
    for needle in ["استراتيجية الحملة", "النسخة", "تعلم الترميز الطبي", "Medical Coding Basics"]:
        assert needle in text, needle


def test_default_folder_comes_from_the_config(monkeypatch, tmp_path):
    from src.agent5 import config
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "default")
    path = pdf_export.export_pdf(campaign(), approved=False)
    assert path.startswith(str(tmp_path / "default"))