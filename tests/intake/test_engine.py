import pytest
from pydantic import BaseModel, Field

from src.intake import engine as e


class Order(BaseModel):
    name: str = Field(min_length=3)
    size: str
    hours: int = Field(gt=0, le=50)
    tags: list[str]
    note: str | None = None


def make(build=lambda a: Order(**a)) -> e.Intake:
    return e.Intake("Order", [
        e.Question("name", "Name", "What is the name?", e.text(3)),
        e.Question("size", "Size", "Which size?", e.choice([("s", "Small"), ("l", "Large")]),
                   options=(("s", "Small"), ("l", "Large"))),
        e.Question("hours", "Hours", "How many hours?", e.integer(1, 50)),
        e.Question("tags", "Tags", "Add tags", e.item(), kind="list"),
        e.Question("note", "Note", "Any note?", e.text(1, 40), optional=True),
    ], build, intro="Hi, let's begin.")


def talk(it, state, *messages):
    return [it.reply(state, m) for m in messages]


def test_full_conversation_builds_the_object():
    it = make()
    state, first = it.start()
    assert first[0] == "Hi, let's begin." and "What is the name?" in first[1]
    talk(it, state, "Widget", "2", "٢٠ hours", "alpha\nbeta", "gamma", "done", "skip")
    assert state.phase == "confirm" and it.progress(state) == (5, 5)
    out = it.reply(state, "yes")
    assert out == ["Great. Starting now."] and state.phase == "done"
    assert state.result == Order(name="Widget", size="l", hours=20, tags=["alpha", "beta", "gamma"], note=None)


def test_bad_answers_are_explained_and_the_question_stays_open():
    it = make()
    state, _ = it.start()
    assert "at least 3" in it.reply(state, "ab")[0] and it.current(state).key == "name"
    it.reply(state, "Widget")
    assert "pick one option" in it.reply(state, "huge")[0]
    assert it.reply(state, "Small") and state.answers["size"] == "s"
    assert "between 1 and 50" in it.reply(state, "99")[0]
    assert "one whole number" in it.reply(state, "3 or 4")[0]
    assert "required" in it.reply(state, "skip")[0]


def test_choice_accepts_number_label_and_unique_part():
    parse = e.choice([("beg", "Beginner"), ("int", "Intermediate"), ("adv", "Advanced")])
    assert parse("1") == "beg" and parse("advanced") == "adv" and parse("inter") == "int" and parse("٣") == "adv"
    with pytest.raises(ValueError):
        parse("e")                               # matches Beginner and Intermediate: ambiguous
    with pytest.raises(ValueError):
        parse("9")


def test_list_needs_an_item_before_done_and_back_removes_the_last_item():
    it = make()
    state, _ = it.start()
    talk(it, state, "Widget", "1", "5")
    assert "at least 1" in it.reply(state, "done")[0]
    it.reply(state, "- first\n- second")
    assert state.buffer == ["first", "second"]
    assert "Removed" in it.reply(state, "back")[0] and state.buffer == ["first"]
    assert "at least 3" in it.reply(state, "ok\nxy")[0] and state.buffer == ["first"]   # both too short: nothing added
    out = it.reply(state, "good\nxy")[0]
    assert "Added 1" in out and "Not added" in out and state.buffer == ["first", "good"]


def test_back_goes_to_the_previous_question_and_forgets_that_answer():
    it = make()
    state, _ = it.start()
    assert it.reply(state, "back") == ["This is the first question."]
    talk(it, state, "Widget", "1")
    out = it.reply(state, "back")
    assert "Which size?" in out[0] and "size" not in state.answers and state.answers["name"] == "Widget"


def test_summary_change_and_cancel():
    it = make()
    state, _ = it.start()
    talk(it, state, "Widget", "1", "5", "alpha", "done", "skip")
    summary = it.reply(state, "hello?")[0]
    assert "Reply **yes**" in summary
    out = it.reply(state, "change 3")
    assert "How many hours?" in out[0] and state.phase == "asking"
    assert "Hours:" in it.reply(state, "7")[0] and state.answers["hours"] == 7        # back to the summary
    it.reply(state, "change 3")
    assert "Hours:" in it.reply(state, "cancel")[-1] and state.answers["hours"] == 7


def test_build_errors_are_reported_at_the_summary():
    def build(answers):
        raise ValueError("The size is not available.")

    it = make(build)
    state, _ = it.start()
    talk(it, state, "Widget", "1", "5", "alpha", "done", "skip")
    out = it.reply(state, "yes")
    assert "cannot submit" in out[0] and "not available" in out[0] and state.phase == "confirm"


def test_pydantic_error_message_is_short_and_names_the_field():
    it = make(lambda a: Order(**{**a, "hours": 0}))
    state, _ = it.start()
    talk(it, state, "Widget", "1", "5", "alpha", "done", "skip")
    assert "hours" in it.reply(state, "yes")[0]


def test_restart_help_and_empty_input():
    it = make()
    state, _ = it.start()
    it.reply(state, "Widget")
    assert "Which size?" in it.reply(state, "help")[0] and "Commands" in it.reply(state, "help")[0]
    assert it.reply(state, "   ") == ["Please type an answer."]
    out = it.reply(state, "restart")
    assert out[0] == "Okay, starting again." and state.answers == {} and "What is the name?" in out[1]


def test_conditional_questions_appear_only_when_needed():
    qs = [e.Question("kind", "Kind", "Kind?", e.choice([("a", "A"), ("b", "B")])),
          e.Question("extra", "Extra", "Extra for B?", e.text(), when=lambda a: a.get("kind") == "b")]
    it = e.Intake("T", qs, lambda a: a)
    state, _ = it.start()
    assert "Reply **yes**" in it.reply(state, "1")[0] and it.progress(state) == (1, 1)
    it.reply(state, "change 1")
    out = it.reply(state, "2")
    assert "Extra for B?" in out[0] and it.progress(state) == (1, 2)


def test_after_submission_nothing_more_is_accepted():
    it = make()
    state, _ = it.start()
    talk(it, state, "Widget", "1", "5", "alpha", "done", "skip", "yes")
    assert "already submitted" in it.reply(state, "hello")[0]


def test_duplicate_question_keys_are_rejected():
    q = e.Question("a", "A", "?", e.text())
    with pytest.raises(ValueError, match="unique"):
        e.Intake("T", [q, q], lambda a: a)