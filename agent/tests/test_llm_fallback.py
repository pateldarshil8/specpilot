from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from specpilot.llm import LLMError
from specpilot.llm.anthropic_client import AnthropicClient

REJECTION = 'Error code: 400 - tool_choice: type "tool" and "any" are not supported for this model.'


class Answer(BaseModel):
    text: str


class _Messages:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(content=item, usage=None)


def _client(script):
    messages = _Messages(script)
    client = AnthropicClient(None, "m", client=SimpleNamespace(messages=messages))
    return client, messages


OK = [SimpleNamespace(type="tool_use", input={"text": "ok"})]
PROSE = [SimpleNamespace(type="text", text="hello")]


def test_falls_back_to_auto_when_forced_choice_is_rejected():
    client, messages = _client([Exception(REJECTION), OK])
    assert client.complete_json(system="s", user="u", schema=Answer).text == "ok"
    first, second = messages.calls
    assert first["tool_choice"]["type"] == "tool"
    assert second["tool_choice"] == {"type": "auto"}
    assert "respond" in second["system"][0]["text"]


def test_remembers_the_fallback_for_later_calls():
    client, messages = _client([Exception(REJECTION), OK, OK])
    client.complete_json(system="s", user="u", schema=Answer)
    client.complete_json(system="s", user="u", schema=Answer)
    assert [c["tool_choice"]["type"] for c in messages.calls] == ["tool", "auto", "auto"]


def test_retries_once_when_auto_mode_answers_in_prose():
    client, messages = _client([Exception(REJECTION), PROSE, OK])
    assert client.complete_json(system="s", user="u", schema=Answer).text == "ok"
    assert len(messages.calls) == 3


def test_gives_up_after_one_prose_retry():
    client, _ = _client([Exception(REJECTION), PROSE, PROSE])
    with pytest.raises(LLMError, match="no structured output"):
        client.complete_json(system="s", user="u", schema=Answer)


def test_other_errors_are_not_swallowed():
    client, messages = _client([Exception("credit balance is too low")])
    with pytest.raises(LLMError, match="credit balance"):
        client.complete_json(system="s", user="u", schema=Answer)
    assert len(messages.calls) == 1


def test_truncated_answer_is_an_explicit_error():
    class Truncated:
        def __init__(self):
            self.calls = []

        def create(self, **kwargs):
            self.calls.append(kwargs)
            return SimpleNamespace(content=[], usage=None, stop_reason="max_tokens")

    messages = Truncated()
    client = AnthropicClient(None, "m", client=SimpleNamespace(messages=messages))
    with pytest.raises(LLMError, match="cut off"):
        client.complete_json(system="s", user="u", schema=Answer)


def test_long_form_stages_get_a_larger_token_budget():
    client, messages = _client([OK, OK])
    client.max_tokens = 4096
    client.complete_json(system="s", user="u", schema=Answer, stage="spec")
    client.complete_json(system="s", user="u", schema=Answer, stage="agent")
    assert [c["max_tokens"] for c in messages.calls] == [16000, 4096]


def test_invalid_structure_is_retried_once_then_accepted():
    bad = [SimpleNamespace(type="tool_use", input={"wrong": 1})]
    client, messages = _client([bad, OK])
    assert client.complete_json(system="s", user="u", schema=Answer).text == "ok"
    assert len(messages.calls) == 2


def test_invalid_structure_twice_raises():
    bad = [SimpleNamespace(type="tool_use", input={"wrong": 1})]
    client, _ = _client([bad, bad])
    with pytest.raises(LLMError, match="did not match"):
        client.complete_json(system="s", user="u", schema=Answer)


def test_agent_decision_tolerates_a_missing_thought():
    from specpilot.schemas import AgentDecision

    decision = AgentDecision.model_validate({"action": {"kind": "done", "completed": True}})
    assert decision.thought == "" and decision.action.completed is True
