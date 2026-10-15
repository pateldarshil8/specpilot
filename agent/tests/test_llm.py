from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from specpilot.config import Settings
from specpilot.llm import LLMError, MockLLM, create_llm
from specpilot.llm.anthropic_client import AnthropicClient


class Answer(BaseModel):
    text: str


def test_mock_returns_queued_answers_in_order():
    llm = MockLLM({"Answer": [{"text": "one"}, Answer(text="two")]})
    assert llm.complete_json(system="s", user="u", schema=Answer).text == "one"
    assert llm.complete_json(system="s", user="u", schema=Answer).text == "two"
    assert [c.schema for c in llm.calls] == ["Answer", "Answer"]


def test_mock_supports_callbacks_and_sees_images():
    seen = {}

    def handler(system, user, images, schema):
        seen["images"] = len(images)
        return {"text": user.upper()}

    llm = MockLLM({"Answer": handler})
    out = llm.complete_json(system="s", user="hi", schema=Answer, images=[b"x"])
    assert out.text == "HI" and seen["images"] == 1


def test_mock_errors_clearly_when_unconfigured_or_exhausted():
    with pytest.raises(LLMError, match="no response configured"):
        MockLLM().complete_json(system="s", user="u", schema=Answer)
    with pytest.raises(LLMError, match="ran out"):
        MockLLM({"Answer": []}).complete_json(system="s", user="u", schema=Answer)


def test_mock_accounts_tokens_by_stage_and_model():
    llm = MockLLM({"Answer": [{"text": "a"}, {"text": "b"}]}, tokens_per_call=(500, 50))
    llm.complete_json(system="s", user="u", schema=Answer, stage="plan", model="m1")
    llm.complete_json(system="s", user="u", schema=Answer, stage="agent", model="m2")
    total = llm.usage.total()
    assert (total.input_tokens, total.output_tokens, total.calls) == (1000, 100, 2)
    assert set(llm.usage.by_stage()) == {"plan", "agent"}


class _FakeMessages:
    def __init__(self, content, usage=None):
        self.content = content
        self.usage = usage
        self.kwargs = {}

    def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(content=self.content, usage=self.usage)


def _client(content, usage=None, **kw):
    messages = _FakeMessages(content, usage)
    client = AnthropicClient(None, "test-model", client=SimpleNamespace(messages=messages), **kw)
    return client, messages


def test_anthropic_client_forces_tool_use_and_parses_result():
    client, messages = _client([SimpleNamespace(type="tool_use", input={"text": "ok"})])
    out = client.complete_json(system="sys", user="usr", schema=Answer, images=[b"\x89PNG..."])
    assert out == Answer(text="ok")
    kw = messages.kwargs
    assert kw["model"] == "test-model"
    assert kw["tool_choice"] == {"type": "tool", "name": "respond"}
    assert kw["tools"][0]["input_schema"]["properties"]["text"]
    blocks = kw["messages"][0]["content"]
    assert blocks[0]["type"] == "image" and blocks[0]["source"]["media_type"] == "image/png"
    assert blocks[-1] == {"type": "text", "text": "usr"}


def test_anthropic_client_caches_the_system_prompt_unless_disabled():
    ok = [SimpleNamespace(type="tool_use", input={"text": "ok"})]
    client, messages = _client(ok)
    client.complete_json(system="sys", user="u", schema=Answer)
    assert messages.kwargs["system"] == [
        {"type": "text", "text": "sys", "cache_control": {"type": "ephemeral"}}
    ]
    client, messages = _client(ok, prompt_caching=False)
    client.complete_json(system="sys", user="u", schema=Answer)
    assert messages.kwargs["system"] == [{"type": "text", "text": "sys"}]


def test_anthropic_client_records_usage_and_honours_model_override():
    usage = SimpleNamespace(
        input_tokens=120,
        output_tokens=30,
        cache_read_input_tokens=800,
        cache_creation_input_tokens=None,
    )
    client, messages = _client([SimpleNamespace(type="tool_use", input={"text": "ok"})], usage)
    client.complete_json(system="s", user="u", schema=Answer, stage="agent", model="cheap-model")
    assert messages.kwargs["model"] == "cheap-model"
    (row,) = client.usage.rows()
    assert (row.stage, row.model) == ("agent", "cheap-model")
    assert row.usage.input_tokens == 120 and row.usage.cache_read_tokens == 800
    assert row.usage.cache_write_tokens == 0 and row.usage.calls == 1


def test_anthropic_client_rejects_missing_or_invalid_output():
    client, _ = _client([SimpleNamespace(type="text", text="hi")])
    with pytest.raises(LLMError, match="no structured output"):
        client.complete_json(system="s", user="u", schema=Answer)
    client, _ = _client([SimpleNamespace(type="tool_use", input={"wrong": 1})])
    with pytest.raises(LLMError, match="did not match"):
        client.complete_json(system="s", user="u", schema=Answer)


def test_create_llm_requires_api_key_and_rejects_unknown_provider():
    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY"):
        create_llm(Settings(llm_provider="anthropic", anthropic_api_key=None, _env_file=None))
    with pytest.raises(LLMError, match="Unknown"):
        create_llm(Settings(llm_provider="nope", _env_file=None))
    assert isinstance(create_llm(Settings(llm_provider="mock", _env_file=None)), MockLLM)


def test_model_routing_falls_back_to_the_default_model():
    s = Settings(_env_file=None, llm_model="big", llm_model_agent="small")
    assert s.model_for("agent") == "small"
    assert s.model_for("verify") == "big" and s.model_for("spec") == "big"
