"""The router's model: a small Groq model through LangChain (the same approach as Agents 2-5)."""
from __future__ import annotations

import os

from . import config


def make_router_llm(http_client=None):
    from langchain_openai import ChatOpenAI

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not set (add it to the .env file).")
    kwargs = {"reasoning_effort": config.REASONING_EFFORT} if "gpt-oss" in config.LLM_MODEL else {}
    if http_client is not None:
        kwargs["http_client"] = http_client
    return ChatOpenAI(model=config.LLM_MODEL, base_url=config.LLM_BASE_URL, api_key=api_key, temperature=0,
                      max_retries=3, **kwargs)
