from src.agent3.alignment import Judgement, Requirement, build_report, verify_requirements
from src.agent3.schemas import AlignmentStatus
from tests.agent3.helpers import FW_TEXT, make_cur, src

REQS = [Requirement(text=t, source_id="S2", quote="q" * 12) for t in "ABC"]


def test_requirements_must_be_quoted_verbatim_from_a_framework_source():
    sources = [src(1, "topic", FW_TEXT), src(2, "framework", FW_TEXT)]
    cands = [
        Requirement(text="Test design", source_id="S2", quote="covers Test Design Techniques including equivalence"),
        Requirement(text="Invented", source_id="S2", quote="This sentence is not in the source at all"),
        Requirement(text="Wrong kind", source_id="S1", quote="covers Test Design Techniques including equivalence"),
        Requirement(text="Unknown src", source_id="S7", quote="covers Test Design Techniques including equivalence"),
        Requirement(text="Too short", source_id="S2", quote="Test"),
        Requirement(text="Test design", source_id="S2", quote="boundary value analysis."),  # duplicate label
    ]
    assert [r.text for r in verify_requirements(cands, sources)] == ["Test design"]


def test_alignment_guards_and_coverage():
    judgements = [Judgement(index=0, status=AlignmentStatus.COVERED, evidence="M1", note="ok"),
                  Judgement(index=1, status=AlignmentStatus.COVERED, evidence="Invented module", note="fake")]
    rep = build_report("FW", REQS, judgements, make_cur())  # index 2 skipped by the model
    assert [i.status.value for i in rep.items] == ["covered", "missing", "missing"]
    assert "rejected" in rep.items[1].note and rep.coverage_percent == 33.3
    assert "not" in rep.disclaimer.lower()


def test_report_without_framework_or_requirements_explains_itself():
    assert "No framework" in build_report(None, [], [], make_cur()).summary_note
    assert "No verifiable requirements" in build_report("FW", [], [], make_cur()).summary_note