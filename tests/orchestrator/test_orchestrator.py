"""The orchestrator: routing, the question flows, review by chat, and the two connected workflows from the brief
(curriculum -> campaign, curriculum -> document)."""
from langchain_core.runnables import RunnableLambda

from src.agent5 import channels
from src.agent5.schemas import Brief
from src.orchestrator.graph import build_graph
from src.orchestrator.router import Context, clean_plan, keyword_classify, make_classifier, make_llm_classifier
from src.orchestrator.schemas import JobInfo, Plan
from tests.orchestrator.helpers import World, approved_record


def feed(world, answers, sid="s1"):
    """Send several answers in a row; returns the last reply."""
    reply = None
    for a in answers:
        reply = world.say(a, sid=sid)
    return reply


CURRICULUM_ANSWERS = ["newly hired nurses", "1", "Assign ICD-10 codes", "done", "12", "skip", "skip", "skip", "skip", "yes"]


def approved_world(tmp_path, **kw):
    """A world where the admin has just created and approved a curriculum (thread c1)."""
    w = World(tmp_path, records=[approved_record("c1")], **kw)
    w.say("create a curriculum for Medical Coding Fundamentals")
    feed(w, CURRICULUM_ANSWERS)
    w.say("approve")
    return w


# ------------------------------------------------------------------ routing
def test_a_lead_can_only_reach_agent_1(tmp_path):
    w = World(tmp_path)
    for text in ("how much is the Flutter course?", "find tenders in Egypt", "create a curriculum for X"):
        r = w.say(text, role="lead")
        assert r.agent == "course_chat" and r.text.startswith("REX:")
    assert w.tenders.calls == [] and w.curriculum.requests == []
    assert w.say("find tenders", role="superuser").agent == "course_chat"          # an unknown role is treated as a lead


def test_admin_course_questions_go_to_agent_1(tmp_path):
    w = World(tmp_path)
    r = w.say("how much is the Flutter course?")
    assert r.agent == "course_chat" and w.chat.calls[0][1] == "how much is the Flutter course?"


def test_admin_tender_request_in_plain_words_runs_agent_2(tmp_path):
    w = World(tmp_path)
    r = w.say("find training tenders in Egypt")
    assert r.agent == "tender_search" and w.tenders.calls[0].countries == ["Egypt"]
    assert "IT Training Services" in r.text and "flagged for review" in r.text and "https://portal.org/t1" in r.text


def test_arabic_requests_are_routed_too(tmp_path):
    w = World(tmp_path)
    assert w.say("ابحث عن مناقصات في مصر").agent == "tender_search" and w.tenders.calls[0].countries == ["Egypt"]


def test_empty_and_unclear_messages(tmp_path):
    w = World(tmp_path)
    assert w.say("   ").text == "Please type a message."
    r = w.say("hello there")
    assert r.agent == "help" and "route your request" in r.text
    assert "route your request" in w.say("help").text


# ------------------------------------------------------------------ curriculum (Agent 3)
def test_curriculum_chat_uses_the_title_in_the_message_and_asks_the_rest(tmp_path):
    w = World(tmp_path)
    r = w.say("create a curriculum for Medical Coding Fundamentals")
    assert r.in_flow and "target audience" in r.text.lower() and "What course would you like to create?" not in r.text
    r = feed(w, CURRICULUM_ANSWERS)
    req = w.curriculum.requests[0]
    assert (req.course_title, req.total_hours, req.skill_level.value) == ("Medical Coding Fundamentals", 12, "Beginner")
    assert not r.in_flow and [j.agent for j in r.waiting] == ["curriculum"]
    assert "Draft curriculum ready" in r.text and "Reply **approve**" in r.text and "not covered: Audit skills" in r.text


def test_wrong_answers_are_explained_and_the_flow_continues(tmp_path):
    w = World(tmp_path)
    w.say("create a curriculum for Medical Coding Fundamentals")
    feed(w, ["newly hired nurses", "1", "an outcome", "done"])
    r = w.say("lots")                                   # the hours question needs a number
    assert "whole number" in r.text and r.in_flow
    assert w.say("exit").text.startswith("Okay, I stopped") and not w.say("what's waiting").in_flow


def test_approve_returns_the_pdf_and_offers_the_next_steps(tmp_path):
    w = World(tmp_path)
    w.say("create a curriculum for Medical Coding Fundamentals")
    feed(w, CURRICULUM_ANSWERS)
    r = w.say("yes approve it")
    assert w.curriculum.reviews == [("c1", True, None)]
    assert r.waiting == [] and [a.label for a in r.artifacts] == ["Approved curriculum (PDF)"]
    assert "marketing campaign" in r.text and "participant guide" in r.text


def test_changes_go_to_agent_3_as_feedback_and_the_new_draft_waits(tmp_path):
    w = World(tmp_path)
    w.say("create a curriculum for Medical Coding Fundamentals")
    feed(w, CURRICULUM_ANSWERS)
    r = w.say("change module 2 to include SQL")
    assert w.curriculum.reviews == [("c1", False, "change module 2 to include SQL")]
    assert "(revised)" in r.text and [j.title for j in r.waiting] == ["Medical Coding Fundamentals (revised)"]


# ------------------------------------------------------------------ connected workflow 1: curriculum -> campaign
def test_campaign_is_built_from_the_curriculum_just_approved(tmp_path):
    w = approved_world(tmp_path)
    r = w.say("create a LinkedIn campaign in Arabic")
    assert "Using the curriculum you just approved" in r.text
    assert "Which approved course" not in r.text and "Which platforms" not in r.text and "Who do you want to reach" in r.text
    r = feed(w, ["hospital nurses new to coding", "1", "skip", "skip", "skip", "yes"])      # audience, objective, 3 optionals
    brief = w.marketing.briefs[0]
    assert brief.course_id == "c1" and brief.language == "ar"
    assert brief.channels == [k for k, label in channels.options() if "LinkedIn post" in label]
    assert "Campaign draft ready" in r.text and [j.agent for j in r.waiting] == ["marketing"]


def test_campaign_approval_is_the_admins_choice_and_says_nothing_is_sent(tmp_path):
    w = approved_world(tmp_path)
    w.say("create a LinkedIn campaign")
    feed(w, ["nurses", "1", "skip", "skip", "skip", "1", "yes"])
    assert w.marketing.calls == []                                       # nothing approved by itself
    r = w.say("approve")
    assert w.marketing.calls == ["approve"] and "nothing is sent or posted automatically" in r.text
    assert [a.label for a in r.artifacts] == ["Approved campaign (PDF)"] and r.waiting == []


def test_the_agents_own_refusal_to_approve_is_shown(tmp_path):
    w = approved_world(tmp_path, refuse_marketing=True)
    w.say("create a LinkedIn campaign")
    feed(w, ["nurses", "1", "skip", "skip", "skip", "1", "yes"])
    r = w.say("approve")
    assert "cannot approve it yet" in r.text and "too long" in r.text and [j.agent for j in r.waiting] == ["marketing"]
    assert w.say("reject").text == "Campaign rejected. Nothing was kept or sent."
    assert w.marketing.calls[-1] == "reject"


def test_a_campaign_needs_an_approved_curriculum(tmp_path):
    w = World(tmp_path, records=[])
    r = w.say("create a LinkedIn campaign")
    assert "no approved curriculum" in r.text.lower() and not r.in_flow


# ------------------------------------------------------------------ connected workflow 2: curriculum -> document
def test_document_is_built_from_the_curriculum_just_approved(tmp_path):
    w = approved_world(tmp_path)
    r = w.say("write a participant guide in Arabic")
    assert "Using the curriculum you just approved" in r.text and "Which document type" not in r.text
    r = feed(w, ["Prospective participants", "skip", "yes"])                 # audience, extra instructions, confirm
    course, request = w.documents.started[0]
    assert course.title == "Medical Coding Fundamentals" and request.doc_type == "participant_guide" and request.language == "ar"
    assert "Draft document ready" in r.text and [j.agent for j in r.waiting] == ["document"]
    r = w.say("approve")
    assert w.documents.reviews == [("d1", True, None)] and [a.label for a in r.artifacts] == ["Approved document (PDF)"]


def test_the_whole_course_launch_workflow_from_the_brief(tmp_path):
    """New course -> curriculum approved -> campaign generated -> admin reviews -> approved; and a document from the same curriculum."""
    w = World(tmp_path, records=[approved_record("c1")])
    w.say("create a curriculum for Medical Coding Fundamentals")
    assert feed(w, CURRICULUM_ANSWERS).waiting[0].agent == "curriculum"
    assert w.say("approve").waiting == []

    w.say("create a LinkedIn campaign")
    assert feed(w, ["nurses", "1", "skip", "skip", "skip", "1", "yes"]).waiting[0].agent == "marketing"
    r = w.say("approve")
    assert r.waiting == [] and r.artifacts

    w.say("write a participant guide")
    r = feed(w, ["participants", "1", "skip", "yes"])                      # audience, language (English), extra, confirm
    assert [j.agent for j in r.waiting] == ["document"]
    r = w.say("approve")
    assert r.waiting == [] and r.artifacts

    assert w.curriculum.reviews == [("c1", True, None)]                   # one curriculum, approved once
    assert w.marketing.briefs[0].course_id == "c1" and w.marketing.calls == ["approve"]
    assert w.documents.started[0][0].title == "Medical Coding Fundamentals" and w.documents.reviews == [("d1", True, None)]


def test_one_message_with_three_requests_runs_the_three_agents_in_order(tmp_path):
    w = World(tmp_path, records=[approved_record("c1")])
    r = w.say("I need a course curriculum for Data Engineering, create a campaign and create a document for this course")
    assert "curriculum -> document -> campaign" in r.text
    assert w.curriculum.requests == [] and r.in_flow                       # Agent 3 questions first
    assert feed(w, CURRICULUM_ANSWERS).waiting[0].agent == "curriculum"
    assert w.curriculum.requests[0].course_title == "Data Engineering"     # title cut at the comma
    r = w.say("approve")                                                   # approval starts the next one (document)
    assert "Next in your request" in r.text and r.in_flow and r.agent == "document"
    r = feed(w, ["4", "participants", "1", "skip", "yes"])
    assert [j.agent for j in r.waiting] == ["document"]
    r = w.say("approve")                                                   # then the campaign
    assert r.agent == "marketing" and r.in_flow
    r = feed(w, ["nurses", "1", "1", "skip", "skip", "skip", "1", "yes"])      # audience, platforms, goal, then the optional ones
    assert [j.agent for j in r.waiting] == ["marketing"], r.text
    assert w.say("approve").waiting == []


def test_a_refused_campaign_draft_is_redrafted_automatically(tmp_path):
    w = World(tmp_path, records=[approved_record("c1")])
    bad = w.marketing._campaign
    state = {"n": 0}
    def flaky(brief, warnings=()):                      # the first two drafts contain a forbidden word
        state["n"] += 1
        return bad(brief, ["found 'free'"] if state["n"] <= 2 else warnings)
    w.marketing._campaign = flaky
    w.say("create a curriculum for Medical Coding Fundamentals")
    feed(w, CURRICULUM_ANSWERS)
    w.say("approve")
    w.say("create a LinkedIn campaign")
    r = feed(w, ["nurses", "1", "skip", "skip", "skip", "1", "yes"])
    assert w.marketing.calls.count("regenerate:all") == 2 and "fresh one" in r.text and "cannot be approved" not in r.text


def test_exit_drops_the_rest_of_a_multi_request(tmp_path):
    w = World(tmp_path)
    w.say("create a curriculum for Data Engineering and a campaign")
    w.say("exit")
    assert w.service.sessions.get("s1")[0].queue == []


# ------------------------------------------------------------------ several drafts, status, memory
def test_with_two_drafts_waiting_it_asks_which_one(tmp_path):
    w = World(tmp_path)
    s, _ = w.service.sessions.get("s1")
    s.jobs = [JobInfo(agent="curriculum", thread_id="c1", title="Coding"), JobInfo(agent="marketing", thread_id="m1", title="Coding")]
    r = w.say("approve")
    assert "More than one draft is waiting" in r.text and w.curriculum.reviews == [] and w.marketing.calls == []
    w.marketing.briefs.append(Brief(course_id="c1", audience="nurses", channels=[channels.options()[0][0]], objective="awareness"))
    w.say("approve the campaign")
    assert w.marketing.calls == ["approve"] and w.curriculum.reviews == []


def test_status_lists_what_is_waiting(tmp_path):
    w = World(tmp_path)
    w.say("create a curriculum for Medical Coding Fundamentals")
    feed(w, CURRICULUM_ANSWERS)
    r = w.say("what's waiting for me?")
    assert "Waiting for your decision" in r.text and "Medical Coding Fundamentals" in r.text
    assert "Nothing is waiting" in World(tmp_path).say("status").text


def test_after_a_restart_drafts_in_review_are_listed_again(tmp_path):
    w = World(tmp_path, records=[approved_record("c9", "Saved draft", status="in_review")])
    r = w.say("what's waiting for me?")
    assert "Saved draft" in r.text and [j.thread_id for j in r.waiting] == ["c9"]


def test_sessions_do_not_mix(tmp_path):
    w = World(tmp_path)
    w.say("create a curriculum for Medical Coding Fundamentals", sid="a")
    assert w.say("what's waiting?", sid="b").waiting == [] and w.say("status", sid="a").in_flow


# ------------------------------------------------------------------ errors and unavailable agents
def test_a_missing_key_disables_only_that_agent(tmp_path):
    w = World(tmp_path, unavailable=("Agent 3",))
    w.say("create a curriculum for Medical Coding Fundamentals")
    r = feed(w, CURRICULUM_ANSWERS)
    assert "is not available" in r.text and "GROQ_API_KEY" in r.text and "other agents still work" in r.text
    assert w.say("how much is the Flutter course?").agent == "course_chat"


def test_an_unexpected_agent_error_does_not_end_the_conversation(tmp_path):
    w = World(tmp_path)
    def boom(request, thread_id=None): raise RuntimeError("model overloaded")
    w.curriculum.start = boom
    w.say("create a curriculum for Medical Coding Fundamentals")
    r = feed(w, CURRICULUM_ANSWERS)
    assert "Something went wrong" in r.text and "model overloaded" in r.text and "Nothing was approved or sent" in r.text
    assert w.say("how much is the Flutter course?").text.startswith("REX:")


def test_approve_with_nothing_waiting_is_not_sent_to_any_agent(tmp_path):
    w = World(tmp_path)
    r = w.say("approve")
    assert w.curriculum.reviews == [] and w.marketing.calls == [] and "route your request" in r.text


# ------------------------------------------------------------------ the router
def test_the_models_plan_is_checked_before_it_is_used():
    ctx = Context()
    plan = clean_plan(Plan(intent="tender_search", countries=["Mars", "egypt", "KSA"], categories=["Technical Training", "nope"],
                           language="klingon", focus="  Ministry   of  Health "), ctx)
    assert plan.countries == ["Egypt", "Saudi Arabia"] and plan.categories == ["Technical Training"]
    assert plan.language == "" and plan.focus == "Ministry of Health"
    assert clean_plan(Plan(intent="approve"), ctx).intent == "unclear"                     # nothing waiting
    waiting = Context(waiting=[JobInfo(agent="curriculum", thread_id="c", title="t")])
    assert clean_plan(Plan(intent="approve", target="marketing"), waiting).target is None   # not waiting: ignored


def test_the_keyword_rules_run_only_when_there_is_no_model_or_it_failed():
    ctx = Context()
    no_model = make_classifier(None)
    assert no_model("find tenders in Saudi Arabia", ctx).countries == ["Saudi Arabia"]
    broken = make_classifier(lambda m, c: (_ for _ in ()).throw(RuntimeError("no key or rate limit")))
    assert broken("create a LinkedIn campaign", ctx).intent == "marketing"


def test_the_models_decision_is_final_even_when_it_says_unclear():
    ctx = Context()
    assert make_classifier(lambda m, c: Plan(intent="unclear"))("find tenders in Egypt", ctx).intent == "unclear"   # no second guess
    assert make_classifier(lambda m, c: Plan(intent="status"))("create a LinkedIn campaign", ctx).intent == "status"


def test_the_model_router_sees_the_context_and_returns_a_plan():
    seen = {}

    class FakeModel:
        def with_structured_output(self, schema, method=None):
            def respond(prompt_value):
                seen["prompt"] = prompt_value.to_string()
                return Plan(intent="curriculum", course_title="AI 101")
            return RunnableLambda(respond)
    classify = make_llm_classifier(FakeModel())
    plan = classify("make a course on AI", Context(waiting=[JobInfo(agent="marketing", thread_id="m", title="Data campaign")], offer="Old"))
    assert plan.intent == "curriculum" and plan.course_title == "AI 101"
    assert "marketing: Data campaign" in seen["prompt"] and "CURRICULUM JUST APPROVED: Old" in seen["prompt"]


def test_keyword_rules_in_english_and_arabic():
    ctx, waiting = Context(), Context(waiting=[JobInfo(agent="curriculum", thread_id="c", title="t")])
    cases = [("find tenders in Egypt", ctx, "tender_search"), ("create a curriculum for X", ctx, "curriculum"),
             ("write a LinkedIn campaign", ctx, "marketing"), ("make a participant guide", ctx, "document"),
             ("how much is the course", ctx, "course_chat"), ("what is pending", ctx, "status"), ("yes", waiting, "approve"),
             ("yes", ctx, "unclear"), ("اعتمد", waiting, "approve"), ("change module 2", waiting, "changes")]
    for text, c, intent in cases:
        assert keyword_classify(text, c).intent == intent, text
    assert keyword_classify("make a participant guide in Arabic", ctx).doc_type == "participant guide"
    assert keyword_classify("approve the campaign", waiting).target == "marketing"


def test_graph_shape(tmp_path):
    w = World(tmp_path)
    drawn = w.service.graph.get_graph()
    assert {"decide", "chat", "tenders", "flow", "start_flow", "review", "status", "meta"} <= set(drawn.nodes)
    assert ("decide", "tenders") in {(e.source, e.target) for e in drawn.edges}


def test_a_long_search_in_one_session_does_not_block_another_session(tmp_path):
    import threading
    w = World(tmp_path)
    started, release = threading.Event(), threading.Event()
    original = w.tenders.search

    def slow_search(prefs, **kw):
        started.set()
        release.wait(timeout=10)                                   # the admin's tender search is "still running"
        return original(prefs)
    w.tenders.search = slow_search
    admin = threading.Thread(target=lambda: w.say("find tenders in Egypt", sid="admin-1"))
    admin.start()
    assert started.wait(timeout=5)
    done = []
    lead = threading.Thread(target=lambda: done.append(w.say("how much is the course?", role="lead", sid="lead-1")))
    lead.start()
    lead.join(timeout=5)
    assert done and done[0].text.startswith("REX:")                # the lead was answered while the search was running
    release.set(); admin.join(timeout=5)
    assert not admin.is_alive()


def test_the_flow_tells_the_admin_how_to_leave_it(tmp_path):
    assert "exit" in World(tmp_path).say("create a curriculum for Medical Coding Fundamentals").text.lower()


# ------------------------------------------------------------------ the model decides, with the conversation in view
def waiting_document_world(tmp_path, classify=None):
    w = World(tmp_path, records=[approved_record("c1")], classify=classify)
    s, _ = w.service.sessions.get("s1")
    s.jobs = [JobInfo(agent="document", thread_id="d1", title="Presentation Outline: Data Mining")]
    return w


def test_when_the_model_says_changes_the_draft_gets_the_feedback(tmp_path):
    w = waiting_document_world(tmp_path, make_classifier(lambda m, c: Plan(intent="changes")))
    r = w.say("write the modules in arabic")
    assert not r.in_flow and w.documents.reviews == [("d1", False, "write the modules in arabic")]
    assert w.curriculum.requests == []


def test_when_the_model_says_a_new_curriculum_a_new_flow_starts_even_with_a_draft_waiting(tmp_path):
    w = waiting_document_world(tmp_path, make_classifier(lambda m, c: Plan(intent="curriculum", course_title="Data Mining")))
    r = w.say("create a new curriculum for Data Mining")
    assert r.in_flow and w.documents.reviews == []                  # the code does not override the model either way


def test_with_several_drafts_waiting_the_model_names_which_one(tmp_path):
    model = make_classifier(lambda m, c: Plan(intent="changes", target="marketing"))
    w = waiting_document_world(tmp_path, model)
    s, _ = w.service.sessions.get("s1")
    s.jobs.append(JobInfo(agent="marketing", thread_id="m1", title="Data campaign"))
    w.marketing.briefs.append(Brief(course_id="c1", audience="nurses", channels=[channels.options()[0][0]], objective="awareness"))
    w.say("make the posts shorter")
    assert w.marketing.calls == ["regenerate:all"] and w.documents.reviews == []


def test_the_model_sees_the_waiting_drafts_and_what_was_just_said(tmp_path):
    """The model needs the conversation to know that 'write the modules in arabic' reacts to the draft just shown."""
    prompts = []

    class FakeModel:
        def with_structured_output(self, schema, method=None):
            def respond(prompt_value):
                prompts.append(prompt_value.to_string())
                return Plan(intent="unclear")
            return RunnableLambda(respond)
    w = waiting_document_world(tmp_path, make_classifier(make_llm_classifier(FakeModel())))
    w.say("hello there")                                           # the model said unclear: REX shows the help text
    w.say("write the modules in arabic")
    first, second = prompts
    assert "RECENT CONVERSATION" in first and "(start of the conversation)" in first
    assert "document: Presentation Outline: Data Mining" in second                              # the waiting draft
    assert "admin: hello there" in second and "assistant: I am not sure what you would like to do" in second   # the last turn
    assert "While a draft is waiting, a message about that draft's content" in second          # the guidance reaches the model


def test_the_recent_conversation_keeps_only_the_last_turns(tmp_path):
    w = World(tmp_path, classify=make_classifier(lambda m, c: Plan(intent="help")))
    for i in range(6):
        w.say(f"message {i}")
    session, _ = w.service.sessions.get("s1")
    assert len(session.recent) == 6 and session.recent[-2][1] == "message 5"


# ------------------------------------------------------------------ country spelling
import pytest
from src.orchestrator.router import Context, keyword_classify, make_classifier
from src.orchestrator.schemas import Plan


@pytest.mark.parametrize("text,country", [("search for tenders in sauida arabia", "Saudi Arabia"),
                                          ("find tenders in Egipt", "Egypt"), ("tenders in KSA", "Saudi Arabia"),
                                          ("tenders in saudi arabia and egypt", None)])
def test_keyword_rules_forgive_a_misspelt_country(text, country):
    plan = keyword_classify(text, Context())
    assert plan.intent == "tender_search" and plan.unknown_countries == []
    assert (country in plan.countries) if country else set(plan.countries) == {"Saudi Arabia", "Egypt"}


def test_a_typo_from_the_model_is_repaired_and_an_unknown_country_is_asked_about(tmp_path):
    classify = make_classifier(lambda m, c: Plan(intent="tender_search", countries=["Sauida Arabia"]))
    assert classify("x", Context()).countries == ["Saudi Arabia"]
    w = World(tmp_path, classify=make_classifier(lambda m, c: Plan(intent="tender_search", countries=["Qatar"])))
    r = w.say("find tenders in Qatar")
    assert "Which country" in r.text and w.tenders.calls == []
    assert keyword_classify("find tenders in Qatar", Context()).unknown_countries == ["Qatar"]


def test_which_courses_can_get_a_campaign_lists_the_approved_curricula_not_the_catalog(tmp_path):
    w = World(tmp_path, records=[approved_record("c1")])
    r = w.say("what courses do you have that we can create a campagin for")
    assert r.agent == "usable_courses" and "approved in Agent 3" in r.text and w.chat.calls == []
    empty = World(tmp_path, records=[]).say("which courses can I make a document for?")
    assert "No curriculum is approved yet" in empty.text


# ------------------------------------------------------------------ understanding the message before asking
MINING = [approved_record("e1", "Data Engineering Foundations for Beginners"), approved_record("m1", "Data Mining Foundations"),
          approved_record("m2", "Data Mining Foundations for Computer Engineering Students")]


def test_a_course_named_in_the_request_is_not_asked_again(tmp_path):
    w = World(tmp_path, records=MINING)
    r = w.say("create a linkedin campaign for the data engineering course")
    assert "Which approved course" not in r.text and "Using the course you named" in r.text
    assert "Who do you want to reach" in r.text


def test_an_ambiguous_course_name_only_offers_the_matching_courses(tmp_path):
    w = World(tmp_path, records=MINING)
    r = w.say("create a campaign for the Data mining course")
    assert "found 2 courses" in r.text and "Data Engineering" not in r.text
    r = w.say("data mining foundations for computer engineering students")      # a name instead of a number
    assert "Who do you want to reach" in r.text


def test_a_side_question_during_a_request_is_answered_and_the_request_stays_open(tmp_path):
    w = World(tmp_path, records=MINING)
    w.say("create a campaign for the Data mining course")
    r = w.say("what are the courses that you have")                           # not an answer to the question
    assert r.agent == "course_chat" and w.chat.calls and "Back to your campaign request" in r.text and "Which approved course" in r.text
    assert r.in_flow
    r = w.say("2")                                                           # the request continues where it stopped
    assert "Who do you want to reach" in r.text


def test_a_model_decides_whether_a_message_answers_the_open_question(tmp_path):
    seen = []
    def llm(message, ctx):
        seen.append(ctx.asking)
        if message.startswith("create"):
            return Plan(intent="marketing", course_title="data engineering")
        return Plan(intent="answer") if message == "nurses" else Plan(intent="course_chat")
    w = World(tmp_path, records=MINING, classify=make_classifier(llm))
    w.say("create a linkedin campaign for the data engineering course")           # now asking "Who do you want to reach?"
    r = w.say("what is the price of the flutter course?")
    assert r.agent == "course_chat" and "Who do you want to reach" in seen[-1]
    assert "Which platforms" in w.say("nurses").text


def test_a_catalog_course_without_an_approved_curriculum_is_explained(tmp_path):
    w = World(tmp_path, records=MINING)
    r = w.say("create a campaign for the Data Engineering (ITIDA Accredited Track 03) course")
    assert "no approved curriculum named exactly" in r.text and "create a curriculum for" in r.text
    assert "Data Engineering Foundations" in r.text and "Data Mining" not in r.text
    r = World(tmp_path, records=MINING).say("create a campaign for the Flutter course")
    assert "could not find an approved curriculum" in r.text


# ------------------------------------------------------------------ never ask what the message already says
from src.orchestrator.schemas import Detail


def test_linkedin_in_the_message_means_the_platform_question_is_not_asked(tmp_path):
    model = make_classifier(lambda m, c: Plan(intent="marketing", platforms=["LinkedIn"],      # the model's loose wording
                                              details=[Detail(key="audience", value="students"),
                                                       Detail(key="objective", value="leads"),
                                                       Detail(key="made_up", value="x")]))
    w = World(tmp_path, records=[approved_record("c1")], classify=model)
    r = w.say("create a Linkedin campaign for students, I want leads")
    assert "From your message I already have" in r.text
    assert "Who do you want to reach" not in r.text and "Which platforms" not in r.text and "goal of this campaign" not in r.text
    assert "budget" in r.text.lower()                                      # the first thing really missing


def test_the_keyword_rules_also_fill_platform_objective_and_budget(tmp_path):
    w = World(tmp_path, records=[approved_record("c1")])
    r = w.say("create a whatsapp campaign aimed at registrations with a budget of 5000 EGP")
    assert "Which platforms" not in r.text and "goal of this campaign" not in r.text and "What is your budget" not in r.text
    assert "Who do you want to reach" in r.text


def test_a_curriculum_request_with_details_skips_those_questions(tmp_path):
    model = make_classifier(lambda m, c: Plan(intent="curriculum", course_title="Data Engineering",
                                              details=[Detail(key="skill_level", value="beginner"),
                                                       Detail(key="total_hours", value="40"),
                                                       Detail(key="learning_outcomes", value="Build pipelines; Use SQL"),
                                                       Detail(key="country", value="Egypt")]))
    w = World(tmp_path, classify=model)
    r = w.say("curriculum for Data Engineering, beginners, 40 hours, outcomes: build pipelines and use SQL, in Egypt")
    for asked in ("skill level", "training hours", "learning outcomes", "Which country"):
        assert asked not in r.text, asked
    assert "Who is the target audience" in r.text
    r = w.say("data analysts")
    assert "Which country" not in r.text and "Which industry" in r.text      # only the optional ones nobody mentioned remain
