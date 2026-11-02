import pytest

from src.agent5 import review
from src.agent5.schemas import Campaign, ChannelContent, Strategy, Variation
from tests.agent5.helpers import COURSE, STRATEGY, WA_GOOD, brief


def campaign() -> Campaign:
    return Campaign(brief=brief(), course=COURSE, strategy=Strategy(text=STRATEGY),
                    channels=[ChannelContent(channel="whatsapp", variations=[Variation(parts={"BODY": t}) for t in WA_GOOD])])


def test_a_good_edit_is_stored_and_the_original_is_untouched():
    old = campaign()
    new = review.edit_part(old, "whatsapp", 2, "body", "  Build real chart-reading skills in 30 hours.  ")
    assert new.channels[0].variations[1].parts["BODY"] == "Build real chart-reading skills in 30 hours."
    assert old.channels[0].variations[1].parts["BODY"] == WA_GOOD[1]
    assert new.problems() == [] and new.approvable


def test_a_bad_edit_is_accepted_but_becomes_a_warning_that_blocks_approval():
    new = review.edit_part(campaign(), "whatsapp", 1, "BODY", "We guarantee you a job after 30 hours.")
    assert new.channels[0].variations[0].warnings and not new.approvable
    assert new.problems()[0].startswith("whatsapp / variation 1: ")


def test_fixing_the_text_clears_the_warning():
    bad = review.edit_part(campaign(), "whatsapp", 1, "BODY", "Free course, hurry!")
    assert not bad.approvable
    assert review.edit_part(bad, "whatsapp", 1, "BODY", WA_GOOD[0]).approvable


def test_duplicate_variations_are_caught_after_an_edit():
    new = review.edit_part(campaign(), "whatsapp", 2, "BODY", WA_GOOD[0])
    assert new.channels[0].warnings and not new.approvable


def test_blank_text_removes_the_part_and_a_missing_required_part_is_flagged():
    new = review.edit_part(campaign(), "whatsapp", 3, "BODY", "   ")
    assert "BODY" not in new.channels[0].variations[2].parts and new.channels[0].variations[2].warnings


@pytest.mark.parametrize("args, message", [(("email", 1, "BODY", "x"), "no 'email' content"),
                                           (("whatsapp", 9, "BODY", "x"), "no variation 9"),
                                           (("whatsapp", 0, "BODY", "x"), "no variation 0"),
                                           (("whatsapp", 1, "SUBJECT", "x"), "not a part of")])
def test_impossible_edits_raise_a_readable_error(args, message):
    with pytest.raises(ValueError, match=message):
        review.edit_part(campaign(), *args)


def test_edit_strategy_is_revalidated():
    ok = review.edit_strategy(campaign(), STRATEGY + " Track replies for each variation.")
    assert ok.strategy.warnings == [] and ok.approvable
    bad = review.edit_strategy(campaign(), STRATEGY + " Post it on TikTok.")
    assert bad.strategy.warnings and not bad.approvable and bad.problems()[0].startswith("Strategy: ")