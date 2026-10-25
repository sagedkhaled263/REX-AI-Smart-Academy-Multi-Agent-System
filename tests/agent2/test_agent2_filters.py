import pytest

from src.agent2 import filters
from tests.agent2.helpers_agent2 import TODAY, raw

# ---- country scope (strict rule) ----
@pytest.mark.parametrize("value,expected", [
    ("Egypt", "Egypt"), ("Cairo, Egypt", "Egypt"), ("مصر", "Egypt"), ("Riyadh, Saudi Arabia", "Saudi Arabia"),
    ("KSA", "Saudi Arabia"), ("السعودية", "Saudi Arabia"),
    ("Germany", None), ("USA", None), ("United Kingdom", None), ("Middle East", None),
    ("Egypt and Saudi Arabia", None), (None, None)])
def test_country_normalisation(value, expected):
    assert filters.normalize_country(value) == expected


def test_tld_used_only_when_model_gave_no_country():
    assert filters.normalize_country(None, "https://etimad.gov.sa/x") == "Saudi Arabia"
    assert filters.normalize_country("Germany", "https://example.sa/x") is None


# ---- rejection rules ----
@pytest.mark.parametrize("kw,reason", [
    (dict(is_tender=False), "not a tender notice"),
    (dict(is_relevant=False), "unrelated to training/education"),
    (dict(category="Construction"), "unrelated to training/education"),
    (dict(country="France"), "outside Egypt/Saudi Arabia"),
    (dict(deadline="2026-10-01"), "expired"),
    (dict(title=" "), "missing title"),
])
def test_reject_reasons(kw, reason):
    assert filters.reject_reason(raw(**kw), TODAY) == reason


def test_closed_tenders_are_rejected_by_model_flag_or_title():
    assert filters.reject_reason(raw(is_open=False), TODAY) == "closed"
    title = "Closed tender — RFP/59/2026 Training Programme — DevelopmentAid"
    assert filters.reject_reason(raw(), TODAY, page_title=title) == "closed"
    assert filters.reject_reason(raw(), TODAY, page_title="Awarded RFQ for training") == "closed"
    assert filters.reject_reason(raw(), TODAY, page_title="Open tender: closed-circuit training") is None


def test_missing_issuer_is_tolerated():
    assert filters.reject_reason(raw(organization=None), TODAY) is None


def test_valid_and_unknown_deadline_are_kept():
    assert filters.reject_reason(raw(), TODAY) is None
    assert filters.reject_reason(raw(deadline=None), TODAY) is None
    assert filters.reject_reason(raw(deadline="garbage"), TODAY) is None


def test_deadline_today_is_not_expired():
    assert filters.reject_reason(raw(deadline="2026-10-23"), TODAY) is None


# ---- duplicates ----
def test_duplicate_detection_exact_and_near():
    fp = filters.fingerprint("IT Training Services", "Ministry X", "Egypt")
    assert filters.is_duplicate(fp, [fp])
    near = filters.fingerprint("IT Training Services 2026", "Ministry X", "Egypt")
    assert filters.is_duplicate(near, [fp])
    other_country = filters.fingerprint("IT Training Services", "Ministry X", "Saudi Arabia")
    assert not filters.is_duplicate(other_country, [fp])
    assert not filters.is_duplicate(filters.fingerprint("Nursing Course", "Ministry X", "Egypt"), [fp])




# ---- cheap checks before the model ----
@pytest.mark.parametrize("url,title,reason", [
    ("https://bid-book.com", "", "website homepage"),
    ("https://www.monafasat.sa/ar", "", "website homepage"),
    ("https://tenders.etimad.sa/", "", "website homepage"),
    ("https://vorocom.com/en/blog/digital-transformation-guide", "", "blog / news / course catalogue page"),
    ("https://ibsacademy.org/courses/top-courses/eg", "", "blog / news / course catalogue page"),
    ("https://x.org/p/1", "The Ultimate Guide to Getting Certified in Saudi Arabia", "guide or course article"),
    ("https://x.org/p/1", "دليلك إلى أكثر الدورات التدريبية طلبا", "guide or course article"),
])
def test_prefilter_skips_pages_that_are_never_notices(url, title, reason):
    assert filters.prefilter_reason(url, title) == reason


@pytest.mark.parametrize("url,title", [
    ("https://www.developmentaid.org/tenders/view/1735564/rfp-training", "RFP - Training Programs in Egypt"),
    ("https://www.globaltenders.com/egypt/eg-education-training-tenders", "Egypt Education and Training bids"),
    ("https://www.tenderint.com/TenderDetailsFree.aspx?lang=en&tdc_id=1", "RFQ Learning Tools"),
    ("https://www.egyptrfp.com/products-services/training-tenders", "Training Tenders in Egypt"),
])
def test_prefilter_keeps_notices_and_listing_pages(url, title):
    assert filters.prefilter_reason(url, title) is None


# ---- the user's answers (SearchPrefs) ----
from datetime import date as _date

from src.agent2.schemas import SearchPrefs


def test_doesnt_matter_answers_mean_no_restriction():
    p = SearchPrefs(focus="Doesn't matter", eligibility="any")
    assert p.focus == "" and p.eligibility == "" and p.is_default()
    assert p.describe().startswith("everything")
    assert filters.preference_reject_reason(raw(), "Egypt", p) is None


@pytest.mark.parametrize("prefs,kw,country,reason", [
    (dict(countries=["Egypt"]), {}, "Saudi Arabia", "outside your selected countries"),
    (dict(categories=["Technical Training"]), {}, "Egypt", "outside your selected categories"),
    (dict(deadline_from=_date(2026, 12, 15)), dict(deadline="2026-12-01"), "Egypt", "deadline before your range"),
    (dict(deadline_until=_date(2026, 11, 30)), dict(deadline="2026-12-01"), "Egypt", "deadline after your range"),
    (dict(eligibility="locally registered"), dict(qualification="unlikely"), "Egypt",
     "does not meet your eligibility requirements"),
])
def test_answers_filter_what_the_model_read(prefs, kw, country, reason):
    assert filters.preference_reject_reason(raw(**kw), country, SearchPrefs(**prefs)) == reason


def test_unknown_deadline_and_matching_answers_are_kept():
    p = SearchPrefs(countries=["Egypt"], categories=["Software and IT Training"],
                    deadline_from=_date(2026, 11, 1), deadline_until=_date(2026, 12, 31))
    assert filters.preference_reject_reason(raw(deadline="2026-12-01"), "Egypt", p) is None
    assert filters.preference_reject_reason(raw(deadline=None), "Egypt", p) is None


def test_focus_matching():
    assert filters.matches_focus({"title": "Ministry of Education RFP", "content": ""}, "education, banking")
    assert not filters.matches_focus({"title": "Hotel RFP", "content": "catering"}, "education")
    assert not filters.matches_focus({"title": "x", "content": "an of"}, "of an")   # words under 3 letters ignored
