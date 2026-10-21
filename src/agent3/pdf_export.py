"""Curriculum -> PDF. Jinja2 renders HTML (autoescape on: model text is untrusted), WeasyPrint prints it."""
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import config
from .schemas import AlignmentReport, Curriculum, CurriculumRequest, SourceRef

_env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                   autoescape=select_autoescape(["html", "j2"]))


def export_pdf(cur: Curriculum, alignment: AlignmentReport, req: CurriculumRequest,
               sources: list[SourceRef], approved: bool, out_dir: Path = config.OUTPUT_DIR) -> str:
    from weasyprint import HTML  # imported lazily: needs system libs (pango), so keep failures local

    cited = {sid for m in cur.modules for sid in m.source_ids} | {i.source for i in alignment.items}
    refs = [s for s in sources if s.id in cited]  # only what the document actually relies on
    html = _env.get_template("curriculum.html.j2").render(
        cur=cur, alignment=alignment, req=req, approved=approved, refs=refs)
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "_", cur.title.lower()).strip("_")[:60] or "curriculum"
    path = out_dir / f"{slug}{'' if approved else '_DRAFT'}.pdf"
    HTML(string=html).write_pdf(path)
    return str(path)