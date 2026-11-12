import json

import httpx
from langchain_core.prompts import ChatPromptTemplate

from src.agent4 import config, llm
from src.agent4.builder import WriterInput, plan_sections
from src.agent4.doc_types import get_spec
from tests.agent4.helpers import COURSE, req


def test_prompt_variables_match_what_we_pass():
    got = set(ChatPromptTemplate.from_messages([("system", llm.WRITER_SYSTEM), ("human", llm.WRITER_HUMAN)]).input_variables)
    assert got == {"language", "doc_name", "purpose", "audience", "section", "guidance", "min_words", "max_words",
                   "module", "others", "extra", "course", "current", "feedback", "errors"}


def _input(language="en", with_module=True):
    spec = get_spec("participant_guide")
    p = next(x for x in plan_sections(spec, COURSE, language) if x.module)
    return WriterInput(doc_name=spec.name[language], purpose=spec.purpose, audience="Participants", language=language,
                       heading=p.heading, spec=p.spec, course=COURSE, module=p.module if with_module else None,
                       other_headings=["Welcome"], extra_instructions="Keep it short", current_text=None,
                       feedback=None, errors=["Too short: 3 words"])


def test_writer_calls_groq_and_returns_plain_text(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"], seen["url"] = json.loads(request.content), str(request.url)
        return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 0, "model": config.LLM_MODEL,
                                         "choices": [{"index": 0, "finish_reason": "stop",
                                                      "message": {"role": "assistant", "content": "Hello **world**"}}],
                                         "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})

    model = llm.make_llm(http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert llm.make_section_writer(model)(_input()) == "Hello **world**"
    sent = json.dumps(seen["body"])
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["body"]["max_completion_tokens"] == config.MAX_OUTPUT_TOKENS and "response_format" not in seen["body"]
    assert "Write in English." in seen["body"]["messages"][0]["content"] and "Foundations of Testing" in sent
    assert "Too short: 3 words" in sent and "Keep it short" in sent


def test_arabic_request_names_the_language(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 0, "model": "m",
                                         "choices": [{"index": 0, "finish_reason": "stop",
                                                      "message": {"role": "assistant", "content": "نص"}}]})

    model = llm.make_llm(http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    llm.make_section_writer(model)(_input("ar"))
    assert "Write in Arabic (Modern Standard Arabic)." in seen["body"]["messages"][0]["content"]


def test_missing_key_message(monkeypatch):
    import pytest
    monkeypatch.setenv("GROQ_API_KEY", "")
    with pytest.raises(RuntimeError, match="GROQ_API_KEY is not set"):
        llm.make_llm()


def test_one_section_prompt_fits_the_free_tier_budget():
    text = llm.WRITER_SYSTEM + llm.WRITER_HUMAN + llm.format_course(COURSE)
    assert len(text) / 4 < 1500    # rough: 4 characters ~ 1 token; the real course is larger, so leave room
