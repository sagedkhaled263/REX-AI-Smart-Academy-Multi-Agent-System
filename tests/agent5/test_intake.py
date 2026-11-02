import pytest

from src.agent5 import channels, intake
from src.agent5.courses import CourseError
from src.agent5.schemas import Brief

COURSES = [("t1", "Medical Coding Basics | Beginner | 2026-10-30"), ("t2", "Python Fundamentals | Beginner | 2026-10-28")]
PLATFORMS = channels.options("en")          # the real registry, so these tests follow it if channels change
NAME = dict(PLATFORMS)


def talk(it, state, *messages):
    return [it.reply(state, m) for m in messages]


def test_full_conversation_builds_the_same_brief_the_form_builds():
    it = intake.build_intake(COURSES)
    state, first = it.start()
    assert "Nothing is sent or published until you approve" in first[0] and "Which approved course" in first[1]
    assert "Medical Coding Basics" in first[1]
    talk(it, state, "1", "Newly hired nurses", "5, 4", "3", "5,000 USD", "Seats are limited this month", "Register today", "1")
    assert state.phase == "confirm"
    summary = it.reply(state, "help")[0] and it._summary(state)
    for needle in ["Medical Coding Basics", "Newly hired nurses", NAME["whatsapp"], NAME["email"], "Registrations",
                   "5,000 USD", "Register today", "English"]:
        assert needle in summary, needle
    assert it.reply(state, "yes") == ["Great. Starting now."]
    assert state.result == Brief(course_id="t1", audience="Newly hired nurses", channels=["whatsapp", "email"],
                                 objective="registrations", budget=5000, currency="USD",
                                 offer="Seats are limited this month", cta="Register today", language="en")


def test_optional_questions_can_be_skipped():
    it = intake.build_intake(COURSES)
    state, _ = it.start()
    talk(it, state, "2", "Career changers", "all", "awareness", "skip", "skip", "skip", "العربية")
    assert it.reply(state, "yes") == ["Great. Starting now."]
    brief = state.result
    assert brief.course_id == "t2" and brief.budget is None and brief.offer is None and brief.cta is None
    assert brief.language == "ar" and len(brief.channels) == 5 and brief.currency == "EGP"


@pytest.mark.parametrize("raw, expected", [("1", ["social_caption"]), ("1, 3", ["social_caption", "linkedin_post"]),
                                           ("5 4", ["whatsapp", "email"]), ("٢،٤", ["ad_copy", "email"]),
                                           ("2,2,2", ["ad_copy"]), ("WhatsApp, email", ["whatsapp", "email"]),
                                           (NAME["linkedin_post"], ["linkedin_post"]), ("ALL", [k for k, _ in PLATFORMS]),
                                           ("الكل", [k for k, _ in PLATFORMS])])
def test_platform_answers(raw, expected):
    assert intake.channel_parser(PLATFORMS)(raw) == expected


@pytest.mark.parametrize("raw", ["", "  ", "9", "1, 9", "tiktok", "0", ",,"])
def test_bad_platform_answers_are_explained(raw):
    with pytest.raises(ValueError):
        intake.channel_parser(PLATFORMS)(raw)


@pytest.mark.parametrize("raw, expected", [("5000", (5000, "EGP")), ("5,000", (5000, "EGP")), (" 800 usd ", (800, "USD")),
                                           ("EGP 12000", (12000, "EGP")), ("٥٠٠٠", (5000, "EGP")), ("1", (1, "EGP"))])
def test_budget_answers(raw, expected):
    assert intake.budget_parser(raw) == expected


@pytest.mark.parametrize("raw", ["", "lots", "0", "5000.50", "5k", "10 20", "99999999999", "5000 dollars"])
def test_bad_budget_answers_are_explained(raw):
    with pytest.raises(ValueError):
        intake.budget_parser(raw)


def test_no_approved_course_is_a_clear_error():
    with pytest.raises(CourseError, match="Approve one in Curriculum Research"):
        intake.build_intake([])


def test_bad_answers_keep_the_question_open_and_lengths_follow_the_config():
    it = intake.build_intake(COURSES)
    state, _ = it.start()
    assert "pick one option" in it.reply(state, "9")[0]
    it.reply(state, "1")
    assert "at least 3" in it.reply(state, "ab")[0]
    assert "too long" in it.reply(state, "x" * 300)[0] and it.current(state).key == "audience"
    it.reply(state, "Nurses")
    assert "did not understand 'tiktok'" in it.reply(state, "tiktok")[0] and it.current(state).key == "channels"
    it.reply(state, "5")
    it.reply(state, "leads")
    assert "whole number" in it.reply(state, "lots")[0] and it.current(state).key == "budget"


def test_change_a_row_from_the_summary():
    it = intake.build_intake(COURSES)
    state, _ = it.start()
    talk(it, state, "1", "Nurses", "5", "1", "skip", "skip", "Register today", "1")
    assert state.phase == "confirm"
    assert "Which platforms" in it.reply(state, "change 3")[0]
    it.reply(state, "4, 5")
    assert state.phase == "confirm" and state.answers["channels"] == ["email", "whatsapp"]
    it.reply(state, "yes")
    assert state.result.channels[0].value == "email" and state.result.objective.value == "awareness"