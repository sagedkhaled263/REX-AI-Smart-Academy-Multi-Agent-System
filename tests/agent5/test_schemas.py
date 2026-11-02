import pytest
from pydantic import ValidationError

from src.agent5.schemas import Brief, Channel, CourseFacts, Objective


def brief(**kw) -> Brief:
    data = dict(course_id="t1", audience="Newly hired nurses", channels=[Channel.WHATSAPP],
                objective=Objective.REGISTRATIONS)
    data.update(kw)
    return Brief(**data)


def test_minimal_brief_uses_defaults():
    b = brief()
    assert b.language == "en" and b.currency == "EGP" and b.budget is None and b.offer is None and b.cta is None


def test_text_is_tidied_and_empty_optionals_become_none():
    b = brief(audience="  Newly   hired\nnurses ", offer="   ", cta="  Register   today ")
    assert b.audience == "Newly hired nurses" and b.offer is None and b.cta == "Register today"


@pytest.mark.parametrize("bad", [dict(audience="ab"), dict(audience="x" * 201), dict(channels=[]),
                                 dict(budget=0), dict(budget=10_000_001), dict(cta="x" * 81),
                                 dict(offer="x" * 201), dict(language="fr"), dict(objective="fame"),
                                 dict(course_id="")])
def test_invalid_answers_are_rejected(bad):
    with pytest.raises(ValidationError):
        brief(**bad)


def test_currency_is_normalised_and_checked():
    assert brief(budget=5000, currency=" usd ").currency == "USD"
    for bad in ["EG", "EGPP", "12$", ""]:
        with pytest.raises(ValidationError, match="3-letter code"):
            brief(currency=bad)


def test_duplicate_channels_are_removed_keeping_order():
    b = brief(channels=["email", "whatsapp", "email"])
    assert b.channels == [Channel.EMAIL, Channel.WHATSAPP]


def test_course_facts_need_positive_hours_and_an_approval_flag():
    facts = CourseFacts(course_id="t1", title="Medical Coding", total_hours=30, approved=True)
    assert facts.level == "Not specified" and facts.outcomes == []
    with pytest.raises(ValidationError):
        CourseFacts(course_id="t1", title="x", total_hours=0, approved=True)
    with pytest.raises(ValidationError):
        CourseFacts(course_id="t1", title="x", total_hours=5)