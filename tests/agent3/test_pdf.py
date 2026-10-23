import subprocess

from src.agent3.alignment import Judgement, Requirement, build_report
from src.agent3.pdf_export import export_pdf
from src.agent3.schemas import AlignmentStatus, SourceRef
from tests.agent3.helpers import REQ, make_cur, src


def test_pdf_export(tmp_path):
    reqs = [Requirement(text="A", source_id="S2", quote="q" * 12)]
    rep = build_report("FW", reqs, [Judgement(index=0, status=AlignmentStatus.COVERED, evidence="M1", note="ok <b>")],
                       make_cur())
    srcs = [src(1, text="a", url="https://example.org/a"), src(2, "framework", url="https://example.org/b"),
            SourceRef(id="S3", kind="topic", title="Uncited", url="https://example.org/c", snippet="z",
                      retrieved_at="2026-10-20")]
    path = export_pdf(make_cur(), rep, REQ, srcs, approved=False, out_dir=tmp_path)
    text = subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True).stdout
    assert "Intro to Testing" in text and "DRAFT" in text and "Coverage score" in text
    assert "<b>" in text  # model text is escaped, not interpreted as HTML
    assert "Source 1" in text and "Source 2" in text and "Uncited" not in text  # only cited sources