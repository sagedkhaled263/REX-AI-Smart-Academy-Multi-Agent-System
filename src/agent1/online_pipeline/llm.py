"""The language model behind the chatbot: Groq.

An `llm` is a function: llm(messages, json_mode=False, temperature=0.2, max_tokens=700) -> reply text.
`messages` is a list of {"role": "system" | "user" | "assistant", "content": text}.
Keeping it a plain function lets the rest of the code be tested without a network or a key.
"""
import os
from pathlib import Path

ENV_PATH = Path(__file__).resolve().parents[3] / ".env"
# Groq changes its model list from time to time. To use another model, set GROQ_MODEL in .env.
DEFAULT_MODEL = "openai/gpt-oss-20b"


def groq_llm():
    """Return an llm backed by Groq (needs GROQ_API_KEY in .env)."""
    from dotenv import load_dotenv
    from groq import Groq

    load_dotenv(ENV_PATH)
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set. Create a .env file in the repo root with the line: GROQ_API_KEY=gsk_...")
    model = os.getenv("GROQ_MODEL", DEFAULT_MODEL)
    client = Groq(api_key=api_key)

    def llm(messages: list[dict], json_mode: bool = False, temperature: float = 0.2, max_tokens: int = 700) -> str:
        extra = {"response_format": {"type": "json_object"}} if json_mode else {}
        if model.startswith("openai/gpt-oss"):
            # These models think before answering; keep that short so it does not use up the token budget.
            extra["reasoning_effort"] = "low"
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_completion_tokens=max_tokens,
            **extra,
        )
        return response.choices[0].message.content or ""

    return llm
