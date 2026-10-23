"""Agent 4 settings. Secrets come from the same .env file as Agent 3."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
CHECKPOINT_DB = ROOT / "data" / "runtime" / "agent4_checkpoints.sqlite"  # gitignored
OUTPUT_DIR = ROOT / "output" / "agent4"                                  # gitignored
LOGO_PATH = ROOT / "app" / "assets" / "andalsuia_academy_logo-removebg-preview.png"                         # printed in the PDF header if present

# ---- LLM (Groq through its OpenAI-compatible endpoint, same approach as Agent 3) ----
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")   # our pick; check console.groq.com/docs/models
REASONING_EFFORT = os.getenv("REASONING_EFFORT", "low")     # gpt-oss models only
LLM_BASE_URL = "https://api.groq.com/openai/v1"
LLM_MAX_RETRIES = 6              # SDK retries on HTTP 429 with backoff
MAX_OUTPUT_TOKENS = 1500         # our pick: bounds one section; Groq's free tier is ~8K tokens/minute
MAX_SECTION_ATTEMPTS = 3         # first try + 2 retries per section

# ---- documents ----
LANGUAGES = {"en": "English", "ar": "Arabic"}
TEMPLATES = ["andalusia_default"]    # "approved templates" the app knows about (see doc_types.py)

# ---- email (all optional; only used when someone clicks "send") ----
MAX_EMAIL_RECIPIENTS = 10


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not set. Add it to the .env file in the project root (see .env.example).")
    return value
