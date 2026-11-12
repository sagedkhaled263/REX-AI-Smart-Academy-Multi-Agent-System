"""The language model behind the chatbot: Groq, called through LangChain.

An `llm` is a function: llm(messages, json_mode=False, temperature=0.2, max_tokens=700) -> reply text.
`messages` is a list of {"role": "system" | "user" | "assistant", "content": text}.
Keeping it a plain function lets the rest of the code be tested without a network or a key.
"""
import os
from pathlib import Path

ENV_PATH = Path(__file__).resolve().parents[3] / ".env"
# Groq changes its model list from time to time. To use another model, set GROQ_MODEL in .env.
DEFAULT_MODEL = "openai/gpt-oss-20b"


GROQ_BASE_URL = "https://api.groq.com/openai/v1"


def groq_llm(chat_model=None, http_client=None):
    """Return an llm backed by Groq through LangChain's ChatOpenAI (needs GROQ_API_KEY in .env).

    Same function as before, so nothing else changes: llm(messages, json_mode, temperature, max_tokens) -> text.
    `chat_model` lets tests (or another provider) supply any LangChain chat model instead.
    """
    if chat_model is None:
        from dotenv import load_dotenv
        from langchain_openai import ChatOpenAI

        load_dotenv(ENV_PATH)
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError("GROQ_API_KEY is not set. Create a .env file in the repo root with the line: GROQ_API_KEY=gsk_...")
        model = os.getenv("GROQ_MODEL", DEFAULT_MODEL)
        kwargs = {"reasoning_effort": "low"} if model.startswith("openai/gpt-oss") else {}   # these models think first: keep it short
        if http_client is not None:
            kwargs["http_client"] = http_client
        chat_model = ChatOpenAI(model=model, base_url=GROQ_BASE_URL, api_key=api_key, max_retries=3, **kwargs)

    def llm(messages: list[dict], json_mode: bool = False, temperature: float = 0.2, max_tokens: int = 700) -> str:
        options = {"temperature": temperature, "max_completion_tokens": max_tokens}
        if json_mode:
            options["response_format"] = {"type": "json_object"}
        content = chat_model.bind(**options).invoke(messages).content
        if isinstance(content, list):   # some models return content blocks
            content = "".join(b.get("text", "") for b in content if isinstance(b, dict))
        return content or ""

    return llm
