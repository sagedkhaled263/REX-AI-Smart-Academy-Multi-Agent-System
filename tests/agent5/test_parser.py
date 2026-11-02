from src.agent5.channels import get_spec
from src.agent5.parser import clean_markdown, parse_variations

EMAIL, WA = get_spec("email"), get_spec("whatsapp")


def test_plain_format():
    raw = ("### 1\nSUBJECT: Learn coding\nPREVIEW: Start today\nBODY: Hello nurses.\n"
           "### 2\nSUBJECT: Build skills\nPREVIEW: Practical\nBODY: Join us.")
    assert parse_variations(raw, EMAIL) == [
        {"SUBJECT": "Learn coding", "PREVIEW": "Start today", "BODY": "Hello nurses."},
        {"SUBJECT": "Build skills", "PREVIEW": "Practical", "BODY": "Join us."}]


def test_decoration_headers_and_quotes_are_tolerated():
    raw = ("Here are your messages:\n\n**Variation 1**\n**BODY:** \"Learn coding today\"\n\n"
           "Variation 2:\n- BODY: *Build skills*\n\n## 3.\nbody: Join us")
    assert parse_variations(raw, WA) == [{"BODY": "Learn coding today"}, {"BODY": "Build skills"}, {"BODY": "Join us"}]


def test_a_repeated_label_starts_a_new_variation_when_headers_are_missing():
    raw = "BODY: first\nBODY: second\nBODY: third"
    assert [v["BODY"] for v in parse_variations(raw, WA)] == ["first", "second", "third"]


def test_multiline_body_is_kept_but_single_line_parts_are_flattened():
    raw = "### 1\nSUBJECT: A long\n  subject line\nPREVIEW: p\nBODY: Line one.\n\nLine two.\n\n\n\nLine three."
    (v,) = parse_variations(raw, EMAIL)
    assert v["SUBJECT"] == "A long subject line"
    assert v["BODY"] == "Line one.\n\nLine two.\n\nLine three."


def test_code_fences_unknown_labels_and_preamble_are_ignored():
    raw = "Sure!\nNote: ignore me\n```\n### 1\nBODY: Hello\n```"
    assert parse_variations(raw, WA) == [{"BODY": "Hello"}]
    assert parse_variations("### 1\nHEADLINE: not a whatsapp label", WA) == []


def test_arabic_text_and_fullwidth_colon():
    raw = "### 1\nBODY: تعلم الترميز الطبي خلال دورة عملية\n### 2\nBODY： انضم إلينا الآن"
    assert parse_variations(raw, WA) == [{"BODY": "تعلم الترميز الطبي خلال دورة عملية"}, {"BODY": "انضم إلينا الآن"}]


def test_nothing_readable_gives_an_empty_list():
    for raw in ["", "I cannot help with that.", "### 1\n### 2"]:
        assert parse_variations(raw, WA) == []


def test_clean_markdown_drops_fences_only():
    assert clean_markdown("```markdown\n## Goal\nText\n```\n") == "## Goal\nText"