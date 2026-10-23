"""Document -> HTML -> PDF. Model text is untrusted, so Markdown is rendered with raw HTML disabled
(markdown-it-py `html: False`) and links are checked by the library."""
from __future__ import annotations

import base64
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markdown_it import MarkdownIt

from . import config
from .schemas import Document
from .textfix import normalize_text

_env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                   autoescape=select_autoescape(["html", "j2"]))
_md = MarkdownIt("commonmark", {"html": False, "breaks": False}).enable("table")

TEXT = {
    "en": {"page": "Page", "of": "of", "draft": "DRAFT - not approved", "kicker": "ANDALUSIA ACADEMY"},
    "ar": {"page": "صفحة", "of": "من", "draft": "مسودة - غير معتمدة", "kicker": "أكاديمية أندلسية"},
}


_BLOCK = re.compile(r"<(p|li|td|th)>(.*?)</\1>", re.S)
_TAG = re.compile(r"<[^>]+>")
_ARABIC_LETTER = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")


def _direction(inner: str) -> str:
    """rtl if the first letter is Arabic, otherwise ltr (WeasyPrint ignores dir="auto", so we decide)."""
    first = next((c for c in _TAG.sub("", inner) if c.isalpha()), "")
    return "rtl" if _ARABIC_LETTER.match(first) else "ltr"


def md_to_html(text: str) -> str:
    """Each paragraph/list item/table cell gets the direction of its own first letter, so an English line
    inside an Arabic document is laid out left-to-right and its full stop stays at the end."""
    html = _md.render(normalize_text(text))
    return _BLOCK.sub(lambda m: f'<{m[1]} dir="{_direction(m[2])}">{m[2]}</{m[1]}>', html)


def _logo_uri() -> str | None:
    try:
        return "data:image/png;base64," + base64.b64encode(config.LOGO_PATH.read_bytes()).decode()
    except OSError:
        return None   # the logo is optional


def render_html(doc: Document, approved: bool) -> str:
    t = TEXT[doc.language]
    sections = [{"heading": s.heading, "html": md_to_html(s.body)} for s in doc.sections]
    return _env.get_template("document.html.j2").render(
        doc=doc, sections=sections, approved=approved, logo_uri=_logo_uri(),
        page_word=t["page"], of_word=t["of"], draft_text=t["draft"], kicker=t["kicker"])


def export_pdf(doc: Document, approved: bool, out_dir: Path = config.OUTPUT_DIR) -> str:
    from weasyprint import HTML     # lazy: needs system libs (pango)

    out_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "_", doc.title.lower()).strip("_")[:50] or doc.doc_type
    path = out_dir / f"{doc.doc_type}_{doc.language}_{slug}{'' if approved else '_DRAFT'}.pdf"
    HTML(string=render_html(doc, approved)).write_pdf(path)
    return str(path)
