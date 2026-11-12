import json

import httpx
from langchain_core.prompts import ChatPromptTemplate

from src.agent3 import config, llm
from tests.agent3.helpers import REQ, make_cur, src


def _vars(system, human):
    return set(ChatPromptTemplate.from_messages([("system", system), ("human", human)]).input_variables)


def test_prompts_have_exactly_the_variables_we_pass():
    assert _vars(llm.GENERATE_SYSTEM, llm.GENERATE_HUMAN) == {
        "title", "audience", "level", "industry", "country", "outcomes", "hours", "framework",
        "assessments", "sources", "previous", "feedback", "errors"}
    assert _vars(llm.EXTRACT_SYSTEM, llm.EXTRACT_HUMAN) == {"max_n", "framework", "sources"}
    assert _vars(llm.JUDGE_SYSTEM, llm.JUDGE_HUMAN) == {"modules", "requirements"}


def test_components_construct(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    model = llm.make_llm()
    assert str(model.openai_api_base).startswith("https://api.groq.com/openai/v1")
    assert model.max_retries == config.LLM_MAX_RETRIES and model.reasoning_effort == config.REASONING_EFFORT
    llm.make_generator(model); llm.make_extractor(model); llm.make_aligner(model)


def test_non_gpt_oss_model_gets_no_reasoning_effort(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setattr(config, "LLM_MODEL", "llama-3.3-70b-versatile")
    assert llm.make_llm().reasoning_effort is None


def test_missing_groq_key_gives_a_clear_message(monkeypatch):
    import pytest
    monkeypatch.setenv("GROQ_API_KEY", "")
    with pytest.raises(RuntimeError, match="GROQ_API_KEY is not set"):
        llm.make_llm()


def test_generator_talks_to_groq_endpoint_and_parses_reply(monkeypatch):
    """Runs the real LangChain chain against a fake HTTP server (no network, no key)."""
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["auth"], seen["body"] = str(request.url), request.headers["authorization"], json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": config.LLM_MODEL,
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": make_cur().model_dump_json()}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})

    model = llm.make_llm(http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    cur = llm.make_generator(model)(REQ, [src(1), src(2)], [], None, None)
    assert cur == make_cur()
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer gsk_test" and seen["body"]["model"] == config.LLM_MODEL
    assert "response_format" in seen["body"] or "tools" in seen["body"]


def test_prompt_fits_a_small_token_budget():
    """Rough guard for Groq's ~8K tokens/minute free tier: 4 chars ~ 1 token."""
    srcs = [src(i, "topic", "x" * config.SNIPPET_CHARS) for i in range(1, config.MAX_TOPIC_SOURCES + 1)] + \
           [src(100 + i, "framework", "x" * config.SNIPPET_CHARS) for i in range(config.MAX_FRAMEWORK_SOURCES)]
    est = (len(llm._format_sources(srcs)) + len(llm.GENERATE_SYSTEM) + len(llm.GENERATE_HUMAN)) / 4
    assert est < 4000, f"first-attempt input is ~{est:.0f} tokens"