"""Agent 5 settings. Paths and limits live here so no other file hard-codes them."""
import os
from pathlib import Path

try:                                                                # same .env file as Agents 3 and 4
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
except ImportError:                                                 # optional: the variables may already be set
    pass

ROOT = Path(__file__).resolve().parents[2]                       # project root (src/agent5/config.py -> ../..)
CHECKPOINT_DB = ROOT / "data" / "runtime" / "agent5_checkpoints.sqlite"
OUTPUT_DIR = ROOT / "output" / "agent5"

ACADEMY_NAME = "Andalusia Academy"         # our pick for the name used in the prompts

LANGUAGES = ("en", "ar")
DEFAULT_CURRENCY = "EGP"       # our pick: the academy works in Egypt. The user can type another 3-letter code.

# Limits on what the user types. Our picks: long enough for real answers, short enough to keep prompts small.
MAX_AUDIENCE_CHARS = 200
MAX_OFFER_CHARS = 200
MAX_CTA_CHARS = 80
MAX_BUDGET = 10_000_000        # sanity cap against typos such as an extra zero or a pasted phone number

# --- the language model (Groq speaks the OpenAI API, so we use langchain-openai with Groq's base URL) ---
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")       # the SAME variable and default as Agents 3 and 4
REASONING_EFFORT = os.getenv("REASONING_EFFORT", "low")          # only sent to gpt-oss models, like Agents 3 and 4
LLM_TEMPERATURE = 0.7          # our pick: marketing copy should vary; validators keep it honest
LLM_MAX_TOKENS = 3500          # a hard stop against runaway output. Reasoning tokens count too, and Arabic uses
                               # roughly 2-3x the tokens of English, so two 1500-character emails need headroom
LLM_MAX_RETRIES = 6            # the SDK retries HTTP 429 (rate limit) with backoff on the free tier
LLM_TIMEOUT_SECONDS = 60
MAX_ATTEMPTS = 3               # our pick: first try plus two retries that receive the validator's complaints