"""Andalusia look-and-feel: colours and font sampled from the Canva mockup."""
import streamlit as st
import base64
from pathlib import Path
BEIGE = "#F4E9E1"   # header band
TERRA = "#BE7764"   # text, borders, accents
LOGO_PATH = Path(__file__).parent / "/home/mohamedehab/REX Ai/REX-AI-Smart-Academy-Multi-Agent-System/app/assets" / "andalsuia_academy_logo-removebg-preview.png"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500&display=swap');
html, body, [class*="css"], .stApp {{ font-family: 'DM Sans', sans-serif; color: {TERRA}; background: #fff; }}
header[data-testid="stHeader"] {{ background: transparent; height: 0; }}   /* keep the sidebar toggle reachable */
[data-testid="stToolbarActions"], [data-testid="stAppDeployButton"], [data-testid="stMainMenu"], [data-testid="stDecoration"] {{ display: none; }}
[data-testid="stExpandSidebarButton"] {{ position: fixed; top: 0.5rem; left: 0.5rem; z-index: 1000000; }}
.block-container {{ padding-top: 0 !important; max-width: 100% !important; }}
.topbar {{ background: {BEIGE}; height: 108px; margin: -1rem -5rem 1.5rem -5rem; padding: 0 3rem;
          display: flex; align-items: center; justify-content: space-between; }}
.topbar img {{ height: 180px; }}
.topbar .title {{ position: absolute; left: 50%; transform: translateX(-50%); font-size: 1.6rem; }}
section[data-testid="stSidebar"] {{ background: #fff; border-right: 3px solid {TERRA}; }}
section[data-testid="stSidebar"] * {{ color: {TERRA}; }}
div[data-testid="stBottom"] > div {{ background: #fff; }}
div[data-testid="stChatInput"] {{ border-top: 2px solid {TERRA}; }}
div[data-testid="stChatInput"] textarea::placeholder {{ color: {TERRA}; text-align: center; }}
.stButton > button {{ background: #fff; color: {TERRA}; border: 2px solid {TERRA}; border-radius: 10px; }}
.stButton > button:hover {{ background: {BEIGE}; border-color: {TERRA}; color: {TERRA}; }}
</style>
"""
ASSETS = Path(__file__).parent / "assets"
_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml"}


def _find_logo() -> Path | None:
    """First image in app/assets, preferring a file whose name contains 'logo'."""
    files = sorted(p for p in ASSETS.glob("*") if p.suffix.lower() in _MIME) if ASSETS.is_dir() else []
    return next((p for p in files if "logo" in p.name.lower()), files[0] if files else None)


@st.cache_data  # caches only a successful read; exceptions are never cached
def _read_logo_b64(path: str) -> str:
    return base64.b64encode(Path(path).read_bytes()).decode()


def _logo_html() -> str:
    path = _find_logo()
    if path is None:
        return "<span>ANDALUSIA ACADEMY</span>"
    return f'<img src="data:{_MIME[path.suffix.lower()]};base64,{_read_logo_b64(str(path))}" alt="Andalusia Academy">'


def apply(title: str = "") -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(f'<div class="topbar">{_logo_html()}<span class="title">{title}</span><span></span></div>',
                unsafe_allow_html=True)
    if _find_logo() is None:   # tell the developer why, instead of failing silently
        found = sorted(p.name for p in ASSETS.glob("*")) if ASSETS.is_dir() else "folder does not exist"
        st.warning(f"Logo not found. Looked in: {ASSETS}. Files there: {found}. "
                   f"Put a .png/.jpg/.svg in that folder.")