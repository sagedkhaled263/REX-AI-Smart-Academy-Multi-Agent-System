import pytest

from src.agent3 import config, research as research_mod
from src.agent3.research import SearchUnavailable
from tests.agent3.helpers import REQ


def fake_search(query):
    return [
        {"title": "Syllabus A", "url": "https://www.example.org/a", "content": "Topics: test design, defects"},
        {"title": "Dup", "url": "https://example.org/a", "content": "same page, other host spelling"},
        {"title": "Blocked", "url": "https://www.pinterest.com/x", "content": "pin"},
        {"title": "Empty", "url": "https://example.org/empty", "content": "   "},
        {"title": "Bad scheme", "url": "javascript:alert(1)", "content": "x"},
        {"title": f"R {query[:20]}", "url": f"https://site{abs(hash(query)) % 1000}.org/p", "content": "text"},
    ]


def test_research_filters_dedupes_numbers_and_tags_kinds():
    srcs = research_mod.research(REQ, fake_search)
    urls = [s.url for s in srcs]
    assert "https://www.example.org/a" in urls and not any("pinterest" in u or "javascript" in u for u in urls)
    assert [s.id for s in srcs] == [f"S{i}" for i in range(1, len(srcs) + 1)]
    assert {s.kind for s in srcs} == {"topic", "framework"}
    assert sum(s.kind == "topic" for s in srcs) <= config.MAX_TOPIC_SOURCES


def test_no_framework_means_no_framework_queries():
    req = REQ.model_copy(update={"framework": None})
    assert all(kind == "topic" for kind, _ in research_mod.build_queries(req))


def test_feedback_round_runs_only_one_query_to_save_credits():
    queries = research_mod.build_queries(REQ, feedback="add docker")
    assert queries == [("topic", "Intro to Testing add docker")]


def test_research_keeps_existing_ids_and_survives_a_failing_query():
    first = research_mod.research(REQ, fake_search)
    more = research_mod.research(REQ, lambda q: [{"title": "New", "url": "https://brand-new.org/x", "content": "fresh"}],
                                 feedback="add docker", existing=first)
    assert [s.id for s in more[:len(first)]] == [s.id for s in first]
    assert more[-1].url == "https://brand-new.org/x"
    calls = {"n": 0}

    def flaky(q):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("rate limited")
        return fake_search(q)

    assert research_mod.research(REQ, flaky)  # first query failed, the rest still produced sources


def test_all_queries_failing_raises_a_clear_error():
    def broken(q):
        raise RuntimeError("usage limit exceeded")

    with pytest.raises(SearchUnavailable) as e:
        research_mod.research(REQ, broken)
    assert "usage limit exceeded" in str(e.value) and "TAVILY_API_KEY" in str(e.value)


def test_search_failure_in_a_review_round_keeps_existing_sources():
    first = research_mod.research(REQ, fake_search)

    def broken(q):
        raise RuntimeError("no credits")

    assert research_mod.research(REQ, broken, feedback="add docker", existing=first) == first


def test_approved_domains_allowlist(monkeypatch):
    monkeypatch.setattr(config, "APPROVED_DOMAINS", ["example.org"])
    srcs = research_mod.research(REQ, fake_search)
    assert srcs and all("example.org" in s.url for s in srcs)


def test_tavily_search_is_built_with_the_configured_depth(monkeypatch):
    seen = {}

    class FakeTavily:
        def __init__(self, **kw):
            seen.update(kw)

        def invoke(self, args):
            return {"results": [{"title": "t", "url": "https://a.org", "content": "c"}]}

    import langchain_tavily
    monkeypatch.setattr(langchain_tavily, "TavilySearch", FakeTavily)
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    search = research_mod.make_tavily_search()
    assert search("q") == [{"title": "t", "url": "https://a.org", "content": "c"}]
    assert seen["search_depth"] == config.TAVILY_SEARCH_DEPTH == "basic" and seen["tavily_api_key"] == "tvly-test"


def test_missing_key_gives_a_clear_message(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "")
    with pytest.raises(RuntimeError, match="TAVILY_API_KEY is not set"):
        research_mod.make_tavily_search()