"""Agent 1 as a LangGraph workflow: routing, memory per conversation, and the LangChain pieces under it."""
import json
import sqlite3
import sys
import types

import httpx
import pytest
from langgraph.checkpoint.sqlite import SqliteSaver

from src.agent1.online_pipeline.graph import Deps, build_graph
from src.agent1.online_pipeline.llm import groq_llm
from src.agent1.online_pipeline.profile import LeadProfile
from src.agent1.online_pipeline.retrieval import Retrieval
from src.agent1.service import Agent1Service

CATALOGUE = [{"course_id": "AA-001", "title_en": "Clinical Documentation"}, {"course_id": "AA-002", "title_en": "OD"}]
OPTIONS = {"departments": [], "levels": ["Beginner", "Intermediate"]}


def make_deps(calls, list_all=False, fail_answer=False):
    def understand(history, llm, options, profile):
        calls.append(("understand", [m["content"] for m in history], profile))
        return {"search_query": "q", "constraints": {"language": "English"}, "list_all": list_all}

    def retrieve(query, embed, constraints, store_dir=None, select=None):
        calls.append(("retrieve", constraints))
        return Retrieval(hits=[{"chunk_id": "AA-001::overview", "text": "t", "metadata": {}, "distance": 0.1}],
                         applied=constraints, courses=["AA-001"])

    def answer(history, retrieval, llm, profile=None):
        calls.append(("answer", retrieval.catalogue))
        if fail_answer:
            raise RuntimeError("model down")
        return f"reply {len([m for m in history if m['role'] == 'user'])}"

    return Deps(embed=None, llm=None, options=OPTIONS, store_dir=None, understand=understand,
                catalogue=lambda store_dir=None: CATALOGUE, format_catalogue=lambda c: "CATALOGUE TEXT",
                retrieve=retrieve, hidden_by_limits=lambda *a, **k: "HIDDEN", answer=answer)


def service(deps):
    saver = SqliteSaver(sqlite3.connect(":memory:", check_same_thread=False))
    return Agent1Service(build_graph(deps, saver))


def test_a_normal_question_goes_through_search():
    calls = []
    r = service(make_deps(calls)).chat("t1", "hello")
    assert [c[0] for c in calls] == ["understand", "retrieve", "answer"]
    assert r.reply == "reply 1" and r.courses == ["AA-001"] and r.chunk_ids == ["AA-001::overview"]
    assert r.filters == {"language": "English"} and r.search_query == "q"


def test_asking_for_everything_skips_the_search_and_gives_the_catalogue():
    calls = []
    service(make_deps(calls, list_all=True)).chat("t1", "show me all courses")
    assert [c[0] for c in calls] == ["understand", "answer"] and ("answer", "CATALOGUE TEXT") in calls


def test_the_conversation_is_remembered_per_thread():
    calls = []
    s = service(make_deps(calls))
    s.chat("a", "first")
    r = s.chat("a", "second")
    assert r.reply == "reply 2" and r.turns == 4
    assert calls[3][1] == ["first", "reply 1", "second"]          # the 2nd turn's understand step saw the 1st turn
    assert s.chat("b", "other").turns == 2                         # another thread starts fresh
    assert [m["role"] for m in s.history("a")] == ["user", "assistant", "user", "assistant"] and s.history("nope") == []


def test_the_intake_profile_is_kept_for_the_whole_conversation():
    calls = []
    s = service(make_deps(calls))
    s.chat("a", "hi", profile=LeadProfile(skill_level="Beginner", max_price_egp=5000))
    s.chat("a", "and now?")                                        # no profile passed this time
    understand_calls = [c for c in calls if c[0] == "understand"]
    assert understand_calls[1][2].max_price_egp == 5000
    retrieve_calls = [c for c in calls if c[0] == "retrieve"]
    assert retrieve_calls[1][1] == {"skill_level": "Beginner", "max_price_egp": 5000, "language": "English"}


def test_a_failed_turn_does_not_change_the_history():
    calls = []
    s = service(make_deps(calls))
    s.chat("a", "ok one")
    bad = service(make_deps([], fail_answer=True))
    with pytest.raises(RuntimeError):
        bad.chat("a", "boom")
    assert bad.history("a") == []                                  # nothing half-saved
    assert len(s.history("a")) == 2
    with pytest.raises(ValueError):
        s.chat("a", "   ")


def test_langchain_model_receives_the_right_request():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 1, "model": "m",
                                         "choices": [{"index": 0, "finish_reason": "stop",
                                                      "message": {"role": "assistant", "content": '{"a": 1}'}}]})
    import os
    os.environ["GROQ_API_KEY"] = "test-key"
    llm = groq_llm(http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    out = llm([{"role": "system", "content": "s"}, {"role": "user", "content": "hi"}], json_mode=True,
              temperature=0.1, max_tokens=55)
    body = seen["body"]
    assert out == '{"a": 1}' and body["response_format"] == {"type": "json_object"}
    assert body["temperature"] == 0.1 and body["max_completion_tokens"] == 55
    assert [m["role"] for m in body["messages"]] == ["system", "user"] and body["model"].startswith("openai/gpt-oss")


def test_the_embedder_is_a_langchain_embeddings_object_and_still_callable(monkeypatch):
    class FakeModel:
        def __init__(self, name): pass
        def encode(self, texts, **kw):
            import numpy as np
            return np.array([[float(len(t)), 1.0] for t in texts])
    monkeypatch.setitem(sys.modules, "sentence_transformers", types.SimpleNamespace(SentenceTransformer=FakeModel))
    from langchain_core.embeddings import Embeddings
    from src.agent1.offline_indexing.embed import sentence_transformer_embedder
    emb = sentence_transformer_embedder()
    assert isinstance(emb, Embeddings)
    assert emb.embed_query("ab") == [float(len("query: ab")), 1.0]
    assert emb.embed_documents(["ab"]) == [[float(len("passage: ab")), 1.0]]
    assert emb(["ab"], is_query=True) == [emb.embed_query("ab")] and emb(["ab"]) == emb.embed_documents(["ab"])
