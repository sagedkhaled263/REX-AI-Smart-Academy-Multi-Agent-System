import json

from src.agent1.online_pipeline import chat, retrieval
from src.agent1.online_pipeline.answer import RULES, build_system_prompt
from src.agent1.online_pipeline.profile import LeadProfile
from src.agent1.online_pipeline.retrieval import to_where, Retrieval, format_catalogue, hidden_by_limits, why_excluded
from src.agent1.online_pipeline.understand import understand

OPTIONS = {"departments": ["Software"], "levels": ["Beginner", "Intermediate"]}
CATALOGUE = [
    {"course_id": "AA-001", "title_en": "Clinical Documentation", "department": "Healthcare", "skill_level": "Intermediate",
     "duration_hours": 40, "price_egp": 9500, "delivery_mode": "Online"},
    {"course_id": "AA-005", "title_en": "Basic POCUS Workshop", "department": "Clinical", "skill_level": "Beginner",
     "duration_hours": 20, "price_egp": 6050, "delivery_mode": None},
    {"course_id": "AA-016", "title_en": "Data Science", "department": "Data & AI", "skill_level": "Beginner",
     "duration_hours": 100, "price_egp": 3000, "delivery_mode": None},
]


def test_rules_forbid_saying_the_shown_courses_are_all_of_them():
    assert "Never say or imply that the courses you show are all" in RULES
    assert "never say the academy does not offer it" in RULES


def test_prompt_states_total_filters_note_and_catalogue():
    r = Retrieval(hits=[], applied={"max_price_egp": 4000}, total_courses=16, note="HIDDEN-NOTE",
                  catalogue=format_catalogue(CATALOGUE))
    prompt = build_system_prompt(r)
    assert "16 courses in total" in prompt and "max_price_egp=4000" in prompt and "HIDDEN-NOTE" in prompt
    assert "AA-005 | Basic POCUS Workshop" in prompt and "format not stated" in prompt
    assert "SEARCH FACTS:\n" not in build_system_prompt(Retrieval(hits=[]))      # nothing to say: prompt unchanged


def test_why_excluded_names_the_limit_that_failed():
    assert why_excluded(CATALOGUE[0], {"max_price_egp": 4000}) == ["costs 9500 EGP, over the budget of 4000 EGP"]
    assert why_excluded(CATALOGUE[1], {"skill_level": "Intermediate"}) == ["level is Beginner, not Intermediate"]
    assert why_excluded(CATALOGUE[2], {"max_price_egp": 4000, "max_duration_hours": 100}) == []


def test_courses_hidden_by_the_budget_are_reported(monkeypatch):
    hit = lambda cid: {"chunk_id": cid, "text": "", "metadata": {"course_id": cid}, "distance": 0.1}
    monkeypatch.setattr(retrieval, "search", lambda *a, **k: [hit("AA-005"), hit("AA-001"), hit("AA-016")])
    monkeypatch.setattr(retrieval, "catalogue", lambda store_dir=None: CATALOGUE)
    note = hidden_by_limits("medical courses", None, {"max_price_egp": 4000}, kept=["AA-016"])
    assert "AA-005" in note and "AA-001" in note and "AA-016" not in note
    assert "over the budget of 4000 EGP" in note and "never say the topic is missing" in note
    assert hidden_by_limits("x", None, {}, kept=[]) == ""                     # no limits, nothing hidden


def test_list_all_gives_the_whole_catalogue_instead_of_a_search(monkeypatch):
    monkeypatch.setattr(chat, "catalogue", lambda store_dir=None: CATALOGUE)
    monkeypatch.setattr(chat, "retrieve", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not search")))
    prompts = []

    def llm(messages, json_mode=False, **kw):
        if json_mode:
            return json.dumps({"search_query": "all courses", "constraints": {}, "list_all": True})
        prompts.append(messages[0]["content"])
        return "ok"
    chat.respond([], "tell me all the courses", None, llm, OPTIONS)
    assert "AA-001 | Clinical Documentation" in prompts[0] and "3 courses in total" in prompts[0]


def test_the_model_decides_what_kind_of_request_it_is_and_the_wording_rules_are_only_the_fallback():
    say = lambda text, request, hist=(): understand([*hist, {"role": "user", "content": text}],
                                                    lambda m, **k: json.dumps({"search_query": "q", "constraints": {}, "request": request}), OPTIONS)
    shown = [{"role": "user", "content": "courses for engineers"}, {"role": "assistant", "content": "AA-014 and AA-004 fit."}]
    assert say("do you have medical courses", "search")["list_all"] is False
    assert say("what courses do you have", "catalogue")["list_all"] is True
    plan = say("anything similar?", "more", shown)                       # no keyword in the sentence: the model decided
    assert plan["exclude"] == ["AA-014", "AA-004"] and plan["list_all"] is False
    assert say("what else", "more")["exclude"] == [] and say("what else", "more")["list_all"] is False   # nothing was shown yet
    limited = understand([{"role": "user", "content": "what courses under 4000"}], lambda m, **k: json.dumps(
        {"search_query": "q", "constraints": {"max_price_egp": 4000}, "request": "catalogue"}), OPTIONS)
    assert limited["list_all"] is False                                    # a stated limit beats "catalogue"
    # fallback: the model gave no usable "request" (or failed), so the wording rules decide
    broken = lambda text, hist=(): understand([*hist, {"role": "user", "content": text}], lambda m, **k: "not json", OPTIONS)
    assert broken("hi")["list_all"] is False and broken("are there more courses")["list_all"] is True
    assert broken("what else do you have", shown)["exclude"] == ["AA-014", "AA-004"]


def test_the_catalogue_turn_never_says_nothing_was_found():
    prompt = build_system_prompt(Retrieval(hits=[], catalogue=format_catalogue(CATALOGUE)))
    context = prompt.split("CONTEXT:\n")[-1]
    assert context == "(no course details were searched; answer from the FULL CATALOGUE)"
    assert "list every course in it" in prompt
    assert build_system_prompt(Retrieval(hits=[])).split("CONTEXT:\n")[-1] == "(nothing found)"   # real empty search


def test_intake_budget_hiding_a_topic_is_explained_to_the_model(monkeypatch):
    monkeypatch.setattr(chat, "catalogue", lambda store_dir=None: CATALOGUE)
    monkeypatch.setattr(chat, "retrieve", lambda q, e, c, store_dir=None, select=None: Retrieval(hits=[], applied=c, courses=["AA-016"]))
    monkeypatch.setattr(chat, "hidden_by_limits", lambda q, e, c, kept, store_dir=None: "HIDDEN: AA-005")
    prompts = []

    def llm(messages, json_mode=False, **kw):
        if json_mode:
            return json.dumps({"search_query": "medical", "constraints": {}, "list_all": False})
        prompts.append(messages[0]["content"])
        return "ok"
    profile = LeadProfile.from_answers(OPTIONS["levels"], budget=4000)
    chat.respond([], "do you have medical courses", None, llm, OPTIONS, profile=profile)
    assert "HIDDEN: AA-005" in prompts[0] and "max_price_egp=4000" in prompts[0]


def test_general_questions_about_the_courses_ask_for_the_full_list():
    from src.agent1.online_pipeline.understand import asks_for_everything as asks
    for text in ("tell me the courses available", "are these only the courses you have", "list all the courses",
                 "What courses do you have?", "how many courses do you offer", "show me the full catalogue",
                 "tell me all the courses you have", "ما هي الكورسات المتاحة", "اعرض كل الدورات"):
        assert asks(text), text
    for text in ("do you have medical courses", "courses under 5000", "beginner courses", "AI courses available",
                 "what will I learn in AA-005", "hello", "do you have medical courses", "Please recommend courses for me. My budget is up to 4000 EGP."):
        assert not asks(text), text


def test_the_wording_check_works_even_when_the_model_misses_it(monkeypatch):
    llm = lambda m, **k: json.dumps({"search_query": "q", "constraints": {}, "request": "catalogue"})
    plan = understand([{"role": "user", "content": "are these only the courses you have"}], llm, OPTIONS)
    assert plan["list_all"] is True


def test_up_to_five_hidden_courses_are_named(monkeypatch):
    many = [{"course_id": f"AA-{i:03d}", "title_en": f"Course {i}", "skill_level": "Beginner",
             "duration_hours": 10, "price_egp": 9000} for i in range(1, 8)]
    hit = lambda cid: {"chunk_id": cid, "text": "", "metadata": {"course_id": cid}, "distance": 0.1}
    monkeypatch.setattr(retrieval, "search", lambda *a, **k: [hit(c["course_id"]) for c in many])
    monkeypatch.setattr(retrieval, "catalogue", lambda store_dir=None: many)
    note = hidden_by_limits("x", None, {"max_price_egp": 4000}, kept=[])
    assert note.count("\n- AA-") == 5 and "AA-005" in note and "AA-006" not in note


def test_a_budget_stated_in_the_chat_also_tells_the_model_what_it_hid(monkeypatch):
    """"do you have medical courses" then "my budget is 4000": no profile, the limit comes from the chat."""
    monkeypatch.setattr(chat, "catalogue", lambda store_dir=None: CATALOGUE)
    monkeypatch.setattr(chat, "retrieve", lambda q, e, c, store_dir=None, select=None: Retrieval(hits=[], applied=c, courses=["AA-016"]))
    monkeypatch.setattr(chat, "hidden_by_limits", lambda q, e, c, kept, store_dir=None: "HIDDEN: AA-005 costs 6050 EGP")
    prompts = []

    def llm(messages, json_mode=False, **kw):
        if json_mode:
            return json.dumps({"search_query": "medical courses", "constraints": {"max_price_egp": 4000}, "list_all": False})
        prompts.append(messages[0]["content"])
        return "ok"
    chat.respond([], "my budget is 4000 egp", None, llm, OPTIONS)
    assert "HIDDEN: AA-005 costs 6050 EGP" in prompts[0]


def test_the_reply_is_told_when_more_courses_fit_than_are_shown():
    from src.agent1.online_pipeline.retrieval import limits_summary
    courses = [{"course_id": f"AA-{i}", "price_egp": 3000, "duration_hours": 10, "skill_level": "Beginner"} for i in range(5)]
    courses.append({"course_id": "AA-9", "price_egp": 9000, "duration_hours": 10, "skill_level": "Beginner"})
    note = limits_summary(courses, {"max_price_egp": 4000}, shown=["AA-0", "AA-1", "AA-2"])
    assert "5 of the academy's courses meet" in note and "3 of them are in CONTEXT" in note
    assert all(f"AA-{i} |" in note for i in range(5)) and "AA-9" not in note        # every course that fits, never the dear one
    assert limits_summary(courses, {"max_price_egp": 4000, "exclude_course_ids": ["AA-0"]}, shown=["AA-1"]) != ""   # "other courses" keeps the list
    assert "never invent" in note
    assert limits_summary(courses, {"max_price_egp": 4000}, shown=[c["course_id"] for c in courses[:5]]) == ""
    assert limits_summary(courses, {"department": "x"}, shown=[]) == ""


def test_other_courses_after_a_recommendation_means_more_of_the_same_topic_not_the_catalogue(monkeypatch):
    from src.agent1.online_pipeline.understand import asks_for_everything, asks_for_more, understand
    history = [{"role": "user", "content": "courses for a computer engineering student"},
               {"role": "assistant", "content": "Data Engineering – AA-014 and Network and Cloud – AA-004 suit you."},
               {"role": "user", "content": "are there any other courses"}]
    assert asks_for_everything("are there any other courses")                 # the wording alone looks like "show everything"
    plan_more = understand(history, lambda m, json_mode=False, **kw: json.dumps(
        {"search_query": "q", "constraints": {}, "request": "more"}), OPTIONS)
    assert plan_more["list_all"] is False and plan_more["exclude"] == ["AA-014", "AA-004"]
    assert asks_for_more("are there any other courses", history[:-1]) == ["AA-014", "AA-004"]
    assert asks_for_more("list all the courses", history[:-1]) == []            # a real request for everything is unchanged
    llm = lambda m, json_mode=False, **kw: json.dumps({"search_query": "other courses for a computer engineering student", "constraints": {}})
    plan = understand(history, llm, OPTIONS)
    assert plan["list_all"] is False and plan["exclude"] == ["AA-014", "AA-004"]
    first = understand(history[:1], llm, OPTIONS)
    assert first["exclude"] == []
    assert to_where({"exclude_course_ids": ["AA-014"]}) == {"course_id": {"$nin": ["AA-014"]}}


def test_course_ids_written_with_a_special_hyphen_are_still_recognised():
    from src.agent1.online_pipeline.understand import already_shown
    reply = "Data Engineering \u2013 AA\u2011014; Flutter \u2013 AA\u2013013; AI Career \u2013 AA\u2212007; Cloud AA 004? no; Testing AA-012"
    assert already_shown([{"role": "assistant", "content": reply}, {"role": "user", "content": "AA-099"}]) == \
        ["AA-014", "AA-013", "AA-007", "AA-012"]                                  # only the assistant's text counts


def test_the_model_keeps_only_the_courses_that_are_related(monkeypatch):
    from src.agent1.online_pipeline import retrieval as r
    from src.agent1.online_pipeline.relevance import select_related

    def hit(cid, dist):
        return {"chunk_id": f"{cid}::overview", "text": "t", "metadata": {"course_id": cid, "section": "overview"}, "distance": dist}
    monkeypatch.setattr(r, "search", lambda *a, **k: [hit("AA-004", 0.14), hit("AA-001", 0.15), hit("AA-012", 0.16)])
    monkeypatch.setattr(r, "course_sections", lambda cid, sections, store_dir=None: [
        {"chunk_id": f"{cid}::overview", "text": "Course: x\nSummary: teaches " + cid, "metadata": {"course_id": cid, "section": "overview"}, "distance": None}])
    records = [{"course_id": c, "title_en": t, "department": d, "target_audience": "x"} for c, t, d in
               (("AA-004", "Network and Cloud", "IT"), ("AA-001", "Clinical Documentation", "Healthcare"), ("AA-012", "Software Testing", "Software"))]
    seen = []

    def llm(messages, json_mode=False, **kw):
        seen.append(messages[1]["content"])
        return json.dumps({"related": ["aa-012", "AA-004", "AA-999"]})   # the excerpt text is checked below           # AA-999 is not a candidate; case is normalised
    judged = r.retrieve("computer engineering", None, select=lambda ids, blurbs=None: select_related("computer engineering", ids, records, llm, blurbs))
    assert judged.courses == ["AA-012", "AA-004"] and judged.dropped == 1          # medical AA-001 dropped, the model's order kept
    assert "Clinical Documentation | field: Healthcare" in seen[0]
    assert r.retrieve("x", None, select=lambda ids, blurbs=None: []).courses == []               # nothing related: nothing is shown
    assert r.retrieve("x", None, select=lambda ids, blurbs=None: None).courses == ["AA-004", "AA-001", "AA-012"]   # check failed: nothing removed
    assert r.retrieve("x", None, {"course_id": "AA-001"}, select=lambda ids, blurbs=None: []).dropped == 0          # a named course is never cut
    for bad in ("not json", json.dumps({"related": "AA-004"}), json.dumps({})):
        assert select_related("x", ["AA-004"], records, lambda m, **k: bad) is None


def test_the_relevance_check_reads_what_each_course_covers():
    from src.agent1.online_pipeline.relevance import select_related
    seen = []
    records = [{"course_id": "AA-007", "title_en": "AI Career Acceleration Program", "department": "AI & Automation", "target_audience": "x"}]
    llm = lambda m, **k: seen.append(m[1]["content"]) or json.dumps({"related": ["AA-007"]})
    assert select_related("data analyst", ["AA-007"], records, llm, {"AA-007": "Generative AI, Prompt Engineering, Data Analysis"}) == ["AA-007"]
    assert "covers: Generative AI, Prompt Engineering, Data Analysis" in seen[0]
    assert "data analysis is related to" in __import__("src.agent1.online_pipeline.relevance", fromlist=["SYSTEM"]).SYSTEM


def test_the_answer_rules_forbid_inventing_courses():
    from src.agent1.online_pipeline.answer import RULES
    assert "Never write a course title, hours or price that is not in CONTEXT" in RULES
