import pytest

from src.agent2 import config, search

# ---- search ----
def test_queries_cover_both_countries_and_both_languages():
    qs = search.build_queries()
    assert {c for c, _ in qs} == {"Egypt", "Saudi Arabia"}
    assert len([1 for c, _ in qs if c == "Egypt"]) <= config.QUERIES_PER_COUNTRY
    assert any(any("؀" <= ch <= "ۿ" for ch in q) for _, q in qs)


def test_collect_filters_blocked_dupes_and_survives_failures():
    calls = {"n": 0}

    def fn(q):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("rate limited")
        return [{"title": "A", "url": "https://a.org/x", "content": "t"},
                {"title": "dup", "url": "https://a.org/x", "content": "t"},
                {"title": "pin", "url": "https://www.pinterest.com/x", "content": "t"},
                {"title": "empty", "url": "https://b.org", "content": " "},
                {"title": "js", "url": "javascript:alert(1)", "content": "t"}]
    errors = []
    hits = search.collect(fn, errors=errors)
    assert [h["url"] for h in hits] == ["https://a.org/x"] and len(errors) == 1


def test_all_searches_failing_raises_clear_error():
    def boom(q):
        raise RuntimeError("quota")
    with pytest.raises(search.SearchUnavailable, match="TAVILY_API_KEY"):
        search.collect(boom)




def test_results_alternate_between_countries():
    def fn(q):
        n = 3 if "Egypt" in q else 2
        return [{"title": q, "url": f"https://{q[:2]}{i}.org/x", "content": "t"} for i in range(n)]
    hits = search.collect(fn, [("Egypt", "Egypt q"), ("Saudi Arabia", "Saudi q")])
    assert [h["country"] for h in hits] == ["Egypt", "Saudi Arabia", "Egypt", "Saudi Arabia", "Egypt"]


def test_junk_domains_are_blocked():
    for url in ("https://www.youtube.com/watch?v=1", "https://www.scribd.com/document/1", "https://news.microsoft.com/x"):
        assert search._blocked(url)
