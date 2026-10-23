from src.agent4.doc_types import SectionSpec, get_spec
from src.agent4.validators import arabic_ratio, validate_section
from tests.agent4.helpers import COURSE

SPEC = SectionSpec("s", {"en": "S", "ar": "س"}, guidance="g", min_words=5, max_words=30)


def words(n, w="word"):
    return " ".join([w] * n)


def test_ok_text_passes():
    assert validate_section(words(10), SPEC, COURSE, "en") == []


def test_empty_short_and_long():
    assert validate_section("  ", SPEC, COURSE, "en") == ["The section is empty."]
    assert any("Too short" in e for e in validate_section(words(2), SPEC, COURSE, "en"))
    assert any("Too long" in e for e in validate_section(words(60), SPEC, COURSE, "en"))


def test_language_checks():
    arabic = "هذا نص عربي طويل بما يكفي للاختبار هنا"
    assert validate_section(arabic, SPEC, COURSE, "ar") == []
    assert any("Arabic" in e for e in validate_section(words(10), SPEC, COURSE, "ar"))
    assert any("English" in e for e in validate_section(arabic, SPEC, COURSE, "en"))


def test_english_module_titles_do_not_break_an_arabic_document():
    text = "هذا نص عربي عن الوحدة Foundations of Testing وكذلك Test Design Techniques هنا"
    assert arabic_ratio(text) < 0.8
    assert validate_section(text, SPEC, COURSE, "ar") == []


def test_accreditation_claims_blocked_in_both_languages():
    assert any("accreditation" in e for e in validate_section(words(8) + " officially accredited by ISTQB", SPEC, COURSE, "en"))
    assert any("accreditation" in e for e in validate_section("هذا نص عربي طويل بما يكفي هذه الدورة معتمدة من الجهة", SPEC, COURSE, "ar"))
    assert validate_section(words(8) + " aligned with the ISTQB syllabus", SPEC, COURSE, "en") == []


def test_lists_modules_requires_every_title():
    spec = get_spec("presentation_outline").sections[0]
    errs = validate_section(words(35) + " Foundations of Testing", spec, COURSE, "en")
    assert any("Test Design Techniques" in e for e in errs)


def test_question_bank_needs_numbered_items_and_answers():
    spec = get_spec("question_bank").sections[0]
    qs = "\n".join(f"{i}. Question {i}?\nA) a B) b\nAnswer: B" for i in range(1, 6))
    assert validate_section(words(80) + "\n" + qs, spec, COURSE, "en") == []
    few = "\n".join(f"{i}. Question {i}?\nAnswer: B" for i in range(1, 3))
    assert any("2 numbered items" in e for e in validate_section(words(80) + "\n" + few, spec, COURSE, "en"))
    no_ans = "\n".join(f"{i}. Question {i}?" for i in range(1, 6))
    assert any("Answer:" in e for e in validate_section(words(80) + "\n" + no_ans, spec, COURSE, "en"))


def test_arabic_gets_a_shorter_length_range():
    from src.agent4.validators import length_range
    assert length_range(SPEC, "en") == (5, 30) and length_range(SPEC, "ar") == (4, 22)