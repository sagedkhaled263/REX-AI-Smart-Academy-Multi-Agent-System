import pytest

from src.agent5 import config, llm


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch):
    """Never read the developer's real .env file during tests."""
    try:
        import dotenv
        monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
    except ImportError:
        pass


def test_a_missing_key_is_a_clear_error(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY is not set"):
        llm.make_llm()


def test_the_model_is_called_with_system_and_user_messages_against_groq(monkeypatch):
    seen = {}

    class FakeChat:
        def __init__(self, **kwargs):
            seen["init"] = kwargs

        def invoke(self, messages):
            seen["messages"] = messages
            return type("Reply", (), {"content": "hello"})()

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setattr("langchain_openai.ChatOpenAI", FakeChat)
    call = llm.make_llm()
    assert call("be careful", "write something") == "hello"
    assert seen["init"]["base_url"] == config.GROQ_BASE_URL and seen["init"]["api_key"] == "gsk_test"
    assert seen["init"]["model"] == config.LLM_MODEL and seen["init"]["max_tokens"] == config.LLM_MAX_TOKENS
    assert [type(m).__name__ for m in seen["messages"]] == ["SystemMessage", "HumanMessage"]
    assert [m.content for m in seen["messages"]] == ["be careful", "write something"]


def test_list_content_is_joined_into_text(monkeypatch):
    class FakeChat:
        def __init__(self, **kwargs): pass
        def invoke(self, messages): return type("Reply", (), {"content": ["a", "b"]})()

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setattr("langchain_openai.ChatOpenAI", FakeChat)
    assert llm.make_llm()("s", "u") == "ab"
    


def test_gpt_oss_models_get_the_reasoning_effort_and_other_models_do_not(monkeypatch):
    seen = []

    class FakeChat:
        def __init__(self, **kwargs): seen.append(kwargs)
        def invoke(self, messages): return type("Reply", (), {"content": "x"})()

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setattr("langchain_openai.ChatOpenAI", FakeChat)
    llm.make_llm("openai/gpt-oss-120b")
    llm.make_llm("llama-3.3-70b-versatile")
    assert seen[0]["reasoning_effort"] == config.REASONING_EFFORT and seen[0]["model"] == "openai/gpt-oss-120b"
    assert "reasoning_effort" not in seen[1] and seen[1]["model"] == "llama-3.3-70b-versatile"


def test_the_default_model_is_the_one_agents_3_and_4_use():
    import os
    if "LLM_MODEL" not in os.environ:                  # a developer's own .env may legitimately override it
        assert config.LLM_MODEL == "openai/gpt-oss-120b"