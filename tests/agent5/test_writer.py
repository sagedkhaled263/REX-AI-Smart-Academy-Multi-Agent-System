import pytest

from src.agent5 import writer
from src.agent5.channels import get_spec
from tests.agent5.helpers import COURSE, CTAS, HEADLINES, STRATEGY, WA_ANSWER, WA_GOOD, Scripted, brief, fmt, router

WA = get_spec("whatsapp")


def test_a_good_first_answer_is_accepted_after_one_call():
    llm = Scripted(WA_ANSWER)
    out = writer.write_channel(WA, brief(), COURSE, llm)
    assert len(llm.calls) == 1 and out.channel == "whatsapp" and out.warnings == []
    assert [v.parts["BODY"] for v in out.variations] == WA_GOOD and all(v.warnings == [] for v in out.variations)


def test_a_rejected_answer_is_retried_with_the_exact_complaint():
    bad = fmt("BODY", [WA_GOOD[0], "We guarantee you will master coding in 30 hours.", WA_GOOD[2]])
    llm = Scripted(bad, WA_ANSWER)
    out = writer.write_channel(WA, brief(), COURSE, llm)
    assert len(llm.calls) == 2 and out.warnings == [] and all(v.warnings == [] for v in out.variations)
    retry_prompt = llm.calls[1][1]
    assert "rejected for these reasons" in retry_prompt and "Variation 2:" in retry_prompt
    assert "guaranteed results" in retry_prompt and "We guarantee you will master" in retry_prompt


def test_when_every_attempt_fails_the_best_one_is_kept_with_its_warnings():
    worst = fmt("BODY", ["We guarantee jobs. Hurry!", "We guarantee results.", "Free course, hurry"])
    better = fmt("BODY", [WA_GOOD[0], "We guarantee results.", WA_GOOD[2]])
    llm = Scripted(worst, better, worst)
    out = writer.write_channel(WA, brief(), COURSE, llm, max_attempts=3)
    assert len(llm.calls) == 3
    assert out.variations[0].warnings == [] and out.variations[1].warnings and out.variations[2].warnings == []


def test_a_failing_model_call_is_a_warning_not_a_crash_and_can_recover():
    out = writer.write_channel(WA, brief(), COURSE, Scripted(RuntimeError("rate limited"), WA_ANSWER))
    assert out.warnings == [] and len(out.variations) == 3
    dead = writer.write_channel(WA, brief(), COURSE, Scripted(RuntimeError("bad key")), max_attempts=2)
    assert dead.variations == [] and "The model call failed: bad key" in dead.warnings[0]


def test_wrong_number_of_variations():
    few = writer.write_channel(WA, brief(), COURSE, Scripted(fmt("BODY", WA_GOOD[:2])), max_attempts=1)
    assert len(few.variations) == 2 and any("exactly 3" in w for w in few.warnings)
    many = writer.write_channel(WA, brief(), COURSE, Scripted(fmt("BODY", WA_GOOD + ["Extra coding skills in 30 hours."])))
    assert len(many.variations) == 3 and many.warnings == []          # extras are dropped, not an error


def test_unreadable_answer_is_reported():
    out = writer.write_channel(WA, brief(), COURSE, Scripted("I cannot help with that."), max_attempts=2)
    assert out.variations == [] and "no readable variations" in out.warnings[0]


def test_the_exact_cta_is_enforced_through_the_retry_loop():
    without = fmt("BODY", WA_GOOD)
    with_cta = fmt("BODY", [t + " Reserve your seat." for t in WA_GOOD])
    llm = Scripted(without, with_cta)
    out = writer.write_channel(WA, brief(cta="Reserve your seat"), COURSE, llm)
    assert len(llm.calls) == 2 and out.warnings == []
    assert "call to action exactly" in llm.calls[1][1]


def test_strategy_accepted_retried_and_best_kept():
    ok = writer.write_strategy(brief(), COURSE, Scripted(STRATEGY))
    assert ok.warnings == [] and ok.text.startswith("## Goal")
    llm = Scripted(STRATEGY + " Reach 10000 people on TikTok.", STRATEGY)
    assert writer.write_strategy(brief(), COURSE, llm).warnings == [] and "10000" in llm.calls[1][1]
    bad = writer.write_strategy(brief(), COURSE, Scripted("too short"), max_attempts=2)
    assert bad.warnings and bad.text == "too short"


def test_max_attempts_must_be_positive():
    with pytest.raises(ValueError):
        writer.write_channel(WA, brief(), COURSE, Scripted(WA_ANSWER), max_attempts=0)


def test_build_campaign_writes_strategy_then_channels_in_plan_order():
    llm = router(campaign_strategy=STRATEGY, **{"Channel: WhatsApp": WA_ANSWER, "Channel: Campaign headlines": HEADLINES,
                                                "Channel: Call-to-action options": CTAS})
    seen = []
    campaign = writer.build_campaign(brief(), COURSE, llm, on_progress=seen.append)
    assert seen == ["strategy", "whatsapp", "headlines", "cta_options"]
    assert [c.channel for c in campaign.channels] == ["whatsapp", "headlines", "cta_options"]
    assert campaign.problems() == [] and campaign.approvable


def test_a_campaign_with_warnings_cannot_be_approved_and_lists_them_with_their_place():
    llm = router(campaign_strategy=STRATEGY, **{"Channel: WhatsApp": fmt("BODY", ["We guarantee it."] + WA_GOOD[1:]),
                                                "Channel: Campaign headlines": HEADLINES,
                                                "Channel: Call-to-action options": CTAS})
    campaign = writer.build_campaign(brief(), COURSE, llm, max_attempts=1)
    assert not campaign.approvable
    assert any(p.startswith("whatsapp / variation 1: ") and "guaranteed" in p for p in campaign.problems())
    


def test_rewrite_replaces_only_the_requested_part():
    llm = router(campaign_strategy=STRATEGY, **{"Channel: WhatsApp": WA_ANSWER, "Channel: Campaign headlines": HEADLINES,
                                                "Channel: Call-to-action options": CTAS})
    first = writer.build_campaign(brief(), COURSE, llm)
    new_wa = fmt("BODY", ["Start medical coding in 30 hours.", "Practical coding for nurses, 3 modules.",
                          "Read charts with confidence through hands-on practice."])
    again = writer.rewrite(first, "whatsapp", Scripted(new_wa))
    assert [v.parts["BODY"] for v in again.channels[0].variations][0] == "Start medical coding in 30 hours."
    assert again.channels[1:] == first.channels[1:] and again.strategy == first.strategy
    assert first.channels[0].variations[0].parts["BODY"] == WA_GOOD[0]          # the original is not mutated


def test_rewrite_strategy_and_unknown_target():
    llm = router(campaign_strategy=STRATEGY, **{"Channel: WhatsApp": WA_ANSWER, "Channel: Campaign headlines": HEADLINES,
                                                "Channel: Call-to-action options": CTAS})
    first = writer.build_campaign(brief(), COURSE, llm)
    new = writer.rewrite(first, "strategy", Scripted(STRATEGY.replace("Raise", "Grow")))
    assert "Grow registrations" in new.strategy.text and new.channels == first.channels
    with pytest.raises(ValueError, match="nothing called 'email'"):
        writer.rewrite(first, "email", Scripted(WA_ANSWER))