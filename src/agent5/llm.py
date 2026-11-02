"""The real model. Groq serves an OpenAI-compatible API, so langchain-openai is pointed at Groq's URL.
Everything else in Agent 5 sees only a plain function `llm(system, user) -> text`."""
from __future__ import annotations

import os

from . import config
from .writer import LLMCall


def make_llm(model: str | None = None) -> LLMCall:
    key = os.environ.get("GROQ_API_KEY")                # config.py has already read the project's .env file
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set. Put it in your .env file (never in the code).")

    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_openai import ChatOpenAI

    name = model or config.LLM_MODEL
    extra = {"reasoning_effort": config.REASONING_EFFORT} if "gpt-oss" in name else {}    # as in Agents 3 and 4
    chat = ChatOpenAI(model=name, base_url=config.GROQ_BASE_URL, api_key=key,
                      temperature=config.LLM_TEMPERATURE, max_tokens=config.LLM_MAX_TOKENS,
                      max_retries=config.LLM_MAX_RETRIES, timeout=config.LLM_TIMEOUT_SECONDS, **extra)

    def call(system: str, user: str) -> str:
        content = chat.invoke([SystemMessage(content=system), HumanMessage(content=user)]).content
        return content if isinstance(content, str) else "".join(str(part) for part in content)

    return call