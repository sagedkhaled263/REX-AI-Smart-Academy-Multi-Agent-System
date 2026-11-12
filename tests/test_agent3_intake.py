from src.agent3.intake import build_intake
from src.agent3.schemas import CurriculumRequest, SkillLevel

FULL = ["Medical Coding", "New nurses", "2", "Assign codes\nRead a chart", "done", "٣٠",
        "Healthcare", "Egypt", "AHIMA", "A capstone coding project"]


def run(messages):
    it = build_intake()
    state, _ = it.start()
    for m in messages:
        it.reply(state, m)
    return it, state


def test_complete_chat_builds_the_same_request_as_the_form():
    it, state = run(FULL)
    assert it.reply(state, "yes") == ["Great. Starting now."]
    assert state.result == CurriculumRequest(
        course_title="Medical Coding", target_audience="New nurses", skill_level=SkillLevel.INTERMEDIATE,
        learning_outcomes=["Assign codes", "Read a chart"], total_hours=30, industry="Healthcare",
        country="Egypt", framework="AHIMA", required_assessments="A capstone coding project")


def test_optional_questions_can_all_be_skipped():
    it, state = run(["Medical Coding", "New nurses", "beginner", "Assign codes", "done", "20",
                     "skip", "skip", "skip", "skip"])
    it.reply(state, "yes")
    req = state.result
    assert req.industry is None and req.framework is None and req.required_assessments is None
    assert req.skill_level is SkillLevel.BEGINNER


def test_hours_limit_matches_the_form():
    it, state = run(["Medical Coding", "New nurses", "1", "Assign codes", "done"])
    assert "between 1 and 500" in it.reply(state, "501")[0]
    assert "between 1 and 500" in it.reply(state, "0")[0]


def test_required_questions_cannot_be_skipped():
    it, state = run([])
    assert "required" in it.reply(state, "skip")[0]