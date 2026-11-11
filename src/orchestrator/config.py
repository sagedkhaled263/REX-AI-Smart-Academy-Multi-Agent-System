"""Orchestrator settings. Secrets come from the same .env file as the agents."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

LLM_MODEL = os.getenv("ROUTER_MODEL", os.getenv("LLM_MODEL", "openai/gpt-oss-20b"))   # a small model is enough to route
REASONING_EFFORT = os.getenv("REASONING_EFFORT", "low")
LLM_BASE_URL = "https://api.groq.com/openai/v1"
STRUCTURED_METHOD = os.getenv("STRUCTURED_METHOD", "json_schema")   # or function_calling (same switch as Agents 2 and 3)
MAX_MESSAGE_CHARS = 2000        # longer messages are cut before they reach the router model
MAX_TENDERS_LISTED = 8          # tenders shown in a chat reply (the dashboard has them all)
MAX_AUTO_REDRAFTS = int(os.getenv("MAX_AUTO_REDRAFTS", "2"))   # fresh campaign drafts tried when Agent 5's own checks refuse the first one
