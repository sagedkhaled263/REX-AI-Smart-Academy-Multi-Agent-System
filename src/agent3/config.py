"""Central settings. Values we chose (not framework rules) are marked 'our pick'."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")  # GROQ_API_KEY, TAVILY_API_KEY; real environment variables win
CHECKPOINT_DB = ROOT / "data" / "runtime" / "agent3_checkpoints.sqlite"  # gitignored
OUTPUT_DIR = ROOT / "output" / "agent3"                                  # gitignored

# Groq model ids change over time: check https://console.groq.com/docs/models before the demo.
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")  # our pick: Groq lists it for json_schema output
# "json_schema" = server-side schema-guided output (only some Groq models). "function_calling" =
# tool-calling fallback that works on most models but is less reliable.
STRUCTURED_METHOD = os.getenv("STRUCTURED_METHOD", "json_schema")
REASONING_EFFORT = os.getenv("REASONING_EFFORT", "low")    # only applied to gpt-oss models (saves tokens)
LLM_BASE_URL = "https://api.groq.com/openai/v1"            # Groq's OpenAI-compatible endpoint
LLM_MAX_RETRIES = 6                                        # the SDK retries HTTP 429 with backoff
MAX_GENERATION_ATTEMPTS = 3                                # our pick: first try + 2 retries

# ---- web research ----
# Tavily bills in credits: a "basic" search costs 1 credit, an "advanced" search costs 2
# (the free plan has 1,000 credits a month). Check your dashboard at app.tavily.com.
TAVILY_SEARCH_DEPTH = os.getenv("TAVILY_SEARCH_DEPTH", "basic")
# Small ON PURPOSE: Groq's free tier allows only ~8K tokens per minute.
# Raise them if you are on a paid plan.
RESULTS_PER_QUERY = 5       # our pick
MAX_TOPIC_SOURCES = 8       # sources about the course topic
MAX_FRAMEWORK_SOURCES = 4   # sources about the accreditation/industry framework
SNIPPET_CHARS = 700         # text kept per source and passed to the model
MAX_REQUIREMENTS = 20       # framework requirements extracted for the alignment report
# "Approved and credible sources" (from the brief). Empty = whole web, which is NOT recommended
# for the final demo: curate this list with your supervisor.
APPROVED_DOMAINS: list[str] = []
BLOCKED_DOMAINS: list[str] = ["pinterest.com", "quora.com"]  # example only


def require_env(name: str) -> str:
    """Read a required secret with a clear error instead of a bare KeyError."""
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not set. Add it to the .env file in the project root "
                           f"(see .env.example).")
    return value