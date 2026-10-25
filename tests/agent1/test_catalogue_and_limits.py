import json

from src.agent1.online_pipeline import chat, retrieval
from src.agent1.online_pipeline.answer import RULES, build_system_prompt
from src.agent1.online_pipeline.profile import LeadProfile
from src.agent1.online_pipeline.retrieval import Retrieval, format_catalogue, hidden_by_limits, why_excluded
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


def test_list_all_is_decided_by_the_wording_not_the_model():
    always_true = lambda m, **k: json.dumps({"search_query": "q", "constraints": {}, "list_all": True})
    assert understand([{"role": "user", "content": "do you have medical courses"}], always_true, OPTIONS)["list_all"] is False
    assert understand([{"role": "user", "content": "are there more courses"}], always_true, OPTIONS)["list_all"] is True
    assert understand([{"role": "user", "content": "hi"}], lambda m, **k: "not json", OPTIONS)["list_all"] is False


def test_the_catalogue_turn_never_says_nothing_was_found():
    prompt = build_system_prompt(Retrieval(hits=[], catalogue=format_catalogue(CATALOGUE)))
    context = prompt.split("CONTEXT:\n")[-1]
    assert context == "(no course details were searched; answer from the FULL CATALOGUE)"
    assert "list every course in it" in prompt
    assert build_system_prompt(Retrieval(hits=[])).split("CONTEXT:\n")[-1] == "(nothing found)"   # real empty search


def test_intake_budget_hiding_a_topic_is_explained_to_the_model(monkeypatch):
    monkeypatch.setattr(chat, "catalogue", lambda store_dir=None: CATALOGUE)
    monkeypatch.setattr(chat, "retrieve", lambda q, e, c, store_dir=None: Retrieval(hits=[], applied=c, courses=["AA-016"]))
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
    llm = lambda m, **k: json.dumps({"search_query": "q", "constraints": {}, "list_all": False})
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
