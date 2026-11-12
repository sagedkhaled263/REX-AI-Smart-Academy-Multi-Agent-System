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


# ---- the user's answers narrow the searches ----
from src.agent2.schemas import SearchPrefs


def test_no_answers_gives_the_same_queries_as_before():
    assert search.build_queries(SearchPrefs()) == search.build_queries()
    assert {c for c, _ in search.build_queries()} == {"Egypt", "Saudi Arabia"}


def test_one_country_and_one_category_mean_fewer_but_several_searches():
    everything = search.build_queries()
    narrow = search.build_queries(SearchPrefs(countries=["Saudi Arabia"], categories=["Technical Training"]))
    assert {c for c, _ in narrow} == {"Saudi Arabia"}
    assert 2 < len(narrow) <= len(everything) / 2
    english = [q for _, q in narrow if q.isascii()]
    assert len(english) == 3                                # all three Technical Training terms
    assert any("vocational" in q for q in english)


def test_several_categories_share_the_query_cap_fairly():
    qs = search.build_queries(SearchPrefs(countries=["Egypt"], categories=["Technical Training", "Corporate Learning"]))
    text = " ".join(q for _, q in qs)
    assert "technical training" in text and "corporate learning" in text
    assert len(qs) <= config.QUERIES_PER_COUNTRY


def test_default_search_uses_one_term_per_category():
    qs = [q for c, q in search.build_queries() if c == "Egypt" and q.isascii()]
    assert any("IT training RFQ" in q for q in qs) and not any("vocational" in q for q in qs)


def test_focus_is_added_to_every_query():
    qs = search.build_queries(SearchPrefs(focus="Ministry of Education"))
    assert all("Ministry of Education" in q for _, q in qs)
