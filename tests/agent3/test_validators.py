from src.agent3.validators import validate_curriculum
from tests.agent3.helpers import IDS, REQ, make_cur


def test_valid_curriculum_passes():
    assert validate_curriculum(make_cur(), REQ, IDS) == []


def test_wrong_hours_flagged():
    assert any("add up to 18" in e for e in validate_curriculum(make_cur(h2=8), REQ, IDS))


def test_uncovered_outcome_flagged():
    cur = make_cur()
    cur.modules[1].covers_outcomes = [0]
    assert any("Learning outcome 1" in e for e in validate_curriculum(cur, REQ, IDS))


def test_out_of_range_outcome_index_flagged():
    cur = make_cur()
    cur.modules[0].covers_outcomes = [0, 5]
    assert any("index 5" in e for e in validate_curriculum(cur, REQ, IDS))


def test_accreditation_claim_flagged():
    cur = make_cur(capstone_project="This course is officially accredited by ISTQB.")
    assert any("accreditation" in e.lower() for e in validate_curriculum(cur, REQ, IDS))


def test_aligned_with_wording_is_allowed():
    assert validate_curriculum(make_cur(objectives=["Aligned with the ISTQB syllabus"]), REQ, IDS) == []


def test_every_module_must_cite_existing_sources():
    cur = make_cur()
    cur.modules[0].source_ids = []
    cur.modules[1].source_ids = ["S9"]
    errs = validate_curriculum(cur, REQ, IDS)
    assert any("cites no web source" in e for e in errs) and any("unknown source id 'S9'" in e for e in errs)