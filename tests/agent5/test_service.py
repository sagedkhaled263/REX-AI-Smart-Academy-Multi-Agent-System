import pytest
from langgraph.checkpoint.memory import InMemorySaver

from src.agent5.courses import CourseError
from src.agent5.service import CampaignError, MarketingService
from tests.agent5.helpers import COURSE, CTAS, HEADLINES, STRATEGY, WA_ANSWER, WA_GOOD, brief, fmt


class Model:
    """A fake model that answers by prompt and records which part of the campaign each call was for."""
    MARKERS = {"strategy": "campaign strategy", "whatsapp": "Channel: WhatsApp",
               "headlines": "Channel: Campaign headlines", "cta_options": "Channel: Call-to-action options"}

    def __init__(self, whatsapp=WA_ANSWER):
        self.whatsapp, self.calls = whatsapp, []

    def __call__(self, system, user):
        answers = {"strategy": STRATEGY, "whatsapp": self.whatsapp, "headlines": HEADLINES, "cta_options": CTAS}
        for key, marker in self.MARKERS.items():
            if marker in user:
                self.calls.append(key)
                return answers[key]
        raise AssertionError("unexpected prompt: " + user[:200])


def lookup(course_id):
    if course_id != COURSE.course_id:
        raise CourseError("That course is not available.")
    return COURSE


def service(model=None, **kw):
    return MarketingService(model or Model(), InMemorySaver(), course_lookup=lookup,
                            now=lambda: "2026-11-02T10:00:00+00:00", **kw)


def test_start_stops_at_the_approval_gate_with_a_complete_campaign():
    svc = service()
    snap = svc.start(brief())
    assert snap.status == "awaiting_approval" and snap.can_approve and snap.problems == []
    assert [c.channel for c in snap.campaign.channels] == ["whatsapp", "headlines", "cta_options"]
    assert snap.approved_at == "" and svc.snapshot("nope") is None


def test_progress_is_reported_while_drafting():
    seen = []
    service().start(brief(), on_progress=seen.append)
    assert seen == ["strategy", "whatsapp", "headlines", "cta_options"]


def test_unknown_course_fails_before_any_model_call():
    model = Model()
    with pytest.raises(CourseError):
        service(model).start(brief(course_id="missing"))
    assert model.calls == []


def test_approve_records_the_time_and_freezes_the_campaign():
    svc = service()
    tid = svc.start(brief()).thread_id
    done = svc.approve(tid)
    assert done.status == "approved" and done.approved_at == "2026-11-02T10:00:00+00:00" and not done.can_approve
    assert svc.snapshot(tid).status == "approved"
    for action in (lambda: svc.approve(tid), lambda: svc.edit_part(tid, "whatsapp", 1, "BODY", "x"),
                   lambda: svc.reject(tid), lambda: svc.regenerate(tid)):
        with pytest.raises(CampaignError, match="is approved"):
            action()


def test_reject_keeps_the_reason():
    svc = service()
    done = svc.reject(svc.start(brief()).thread_id, "  Wrong audience  ")
    assert done.status == "rejected" and done.reject_reason == "Wrong audience"


def test_unknown_thread():
    with pytest.raises(CampaignError, match="not found"):
        service().approve("a5-missing")


def test_approval_is_refused_while_a_warning_remains_and_allowed_after_it_is_fixed():
    svc = service()
    tid = svc.start(brief()).thread_id
    bad = svc.edit_part(tid, "whatsapp", 1, "BODY", "We guarantee you a job.")
    assert bad.status == "awaiting_approval" and not bad.can_approve and bad.problems
    refused = svc.approve(tid)
    assert refused.status == "awaiting_approval" and "Cannot approve yet" in refused.note
    fixed = svc.edit_part(tid, "whatsapp", 1, "BODY", WA_GOOD[0])
    assert fixed.can_approve and fixed.note == ""
    assert svc.approve(tid).status == "approved"


def test_a_draft_that_arrives_with_warnings_cannot_be_approved():
    bad = fmt("BODY", ["We guarantee it."] + WA_GOOD[1:])
    svc = service(Model(whatsapp=bad), max_attempts=1)
    snap = svc.start(brief())
    assert snap.status == "awaiting_approval" and not snap.can_approve
    assert "Cannot approve" in svc.approve(snap.thread_id).note


def test_a_bad_request_becomes_a_note_and_changes_nothing():
    svc = service()
    snap = svc.start(brief())
    after = svc.edit_part(snap.thread_id, "email", 1, "BODY", "x")
    assert "no 'email' content" in after.note and after.campaign == snap.campaign and after.status == "awaiting_approval"
    assert "nothing called 'tiktok'" in svc.regenerate(snap.thread_id, "tiktok").note
    assert svc.edit_part(snap.thread_id, "whatsapp", 1, "BODY", WA_GOOD[0]).note == ""      # the note clears


def test_edit_strategy_goes_through_the_gate():
    svc = service()
    tid = svc.start(brief()).thread_id
    bad = svc.edit_strategy(tid, STRATEGY + " Advertise on TikTok.")
    assert not bad.can_approve and bad.problems[0].startswith("Strategy: ")
    assert svc.edit_strategy(tid, STRATEGY).can_approve


def test_regenerating_one_channel_calls_the_model_only_for_that_channel():
    model = Model()
    svc = service(model)
    tid = svc.start(brief()).thread_id
    model.calls.clear()
    snap = svc.regenerate(tid, "whatsapp")
    assert model.calls == ["whatsapp"] and snap.status == "awaiting_approval" and snap.can_approve


def test_regenerating_everything_and_the_strategy():
    model = Model()
    svc = service(model)
    tid = svc.start(brief()).thread_id
    model.calls.clear()
    svc.regenerate(tid, "strategy")
    assert model.calls == ["strategy"]
    model.calls.clear()
    svc.regenerate(tid)
    assert model.calls == ["strategy", "whatsapp", "headlines", "cta_options"]


def test_a_pending_approval_survives_a_restart(tmp_path):
    db = tmp_path / "data" / "runtime" / "checkpoints.sqlite"          # the folder does not exist yet
    first = MarketingService.open(Model(), db, course_lookup=lookup)
    tid = first.start(brief()).thread_id
    first.close()

    def no_model(system, user):
        raise AssertionError("the model must not be called when only resuming")

    second = MarketingService.open(no_model, db, course_lookup=lookup)
    snap = second.snapshot(tid)
    assert snap.status == "awaiting_approval" and snap.can_approve and snap.campaign.course.title == COURSE.title
    assert second.approve(tid).status == "approved"
    second.close()
    third = MarketingService.open(no_model, db, course_lookup=lookup)
    assert third.snapshot(tid).status == "approved"                     # and the decision is durable too
    third.close()
    


def test_recent_lists_campaigns_and_survives_a_restart(tmp_path):
    db = tmp_path / "c.sqlite"
    first = MarketingService.open(Model(), db, course_lookup=lookup)
    a = first.start(brief()).thread_id
    b = first.start(brief()).thread_id
    first.approve(a)
    first.close()
    second = MarketingService.open(Model(), db, course_lookup=lookup)
    found = {s.thread_id: s.status for s in second.recent()}
    assert found == {a: "approved", b: "awaiting_approval"}
    assert len(second.recent(limit=1)) == 1
    second.close()


def test_recent_is_empty_for_a_new_database():
    assert service().recent() == []


def test_build_default_service_uses_the_real_factory_and_the_configured_database(monkeypatch, tmp_path):
    from src.agent5 import config, llm, service as service_module
    monkeypatch.setattr(config, "CHECKPOINT_DB", tmp_path / "x" / "db.sqlite")
    monkeypatch.setattr(llm, "make_llm", lambda model=None: Model())
    svc = service_module.build_default_service()
    assert isinstance(svc, MarketingService) and (tmp_path / "x" / "db.sqlite").exists()
    svc.close()