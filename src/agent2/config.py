"""Central settings for Agent 2. Values we chose (not framework rules) are marked 'our pick'."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")  # real environment variables win
DB_PATH = ROOT / "data" / "runtime" / "agent2.sqlite"  # gitignored

# ---- LLM (Groq, OpenAI-compatible endpoint) ----
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-20b")
STRUCTURED_METHOD = os.getenv("STRUCTURED_METHOD", "json_schema")  # or function_calling
REASONING_EFFORT = os.getenv("REASONING_EFFORT", "low")
LLM_BASE_URL = "https://api.groq.com/openai/v1"
LLM_MAX_RETRIES = 6
RATE_LIMIT_WAIT = 30           # our pick: seconds to wait before one extra try after a per-minute 429

# ---- search (Tavily bills credits: basic = 1, advanced = 2 per search) ----
TAVILY_SEARCH_DEPTH = os.getenv("TAVILY_SEARCH_DEPTH", "basic")
RESULTS_PER_QUERY = 5          # our pick
QUERIES_PER_COUNTRY = 6        # our pick: caps credits per run
MAX_RESULTS_TO_ANALYZE = 50    # our pick: caps LLM tokens per run (Groq free tier is small)
EXTRACT_WORKERS = 2            # our pick: parallel model calls (keep low for Groq rate limits)
SEEN_TTL_DAYS = 7              # our pick: a page the model already judged is not re-read for this long
SNIPPET_CHARS = 4000           # page text passed to the model per result
BLOCKED_DOMAINS: list[str] = ["pinterest.com", "quora.com", "linkedin.com", "facebook.com", "instagram.com",
                              "x.com", "twitter.com",   # social posts: teasers, rarely the actual notice
                              "youtube.com", "youtu.be", "scribd.com", "news.microsoft.com",
                              "fandaqah.com", "cloudtopia.net"]  # seen in debug runs: never a tender

# ---- scope (brief: strict) ----
COUNTRIES = ("Egypt", "Saudi Arabia")
FLAG_IMMEDIATELY = "Egypt"     # business rule: Egypt is flagged for review right away
CATEGORIES = ("Education and Training", "Technical Training", "Professional Development",
              "Digital Transformation", "Software and IT Training", "Corporate Learning")

# Used by the model to judge whether the academy may qualify. Edit to match the academy.
ACADEMY_PROFILE = os.getenv("ACADEMY_PROFILE", (
    "Andalusia Academy is a professional training academy offering instructor-led and online "
    "courses in software and IT, AI, business and related fields to individuals and companies."))

# ---- email alerts (all optional: without SMTP_HOST only in-app alerts are produced) ----
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
ALERT_EMAIL_FROM = os.getenv("ALERT_EMAIL_FROM", SMTP_USER)
ALERT_EMAIL_TO = [a.strip() for a in os.getenv("ALERT_EMAIL_TO", "").split(",") if a.strip()]


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not set. Add it to the .env file in the project root "
                           f"(see .env.example).")
    return value
