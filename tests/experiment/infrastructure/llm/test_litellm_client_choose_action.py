from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCallFailed,
    ActionChoosingRefusedForPayment,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.experiment.infrastructure.llm.litellm_client import LiteLLMClient
from ai_rpg_world.experiment.infrastructure.llm.llm_api_call_exception import LlmApiCallException


@pytest.fixture(autouse=True)
def isolate_litellm_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("OPENAI_API_BASE", "OPENROUTER_PROVIDER", "OPENROUTER_QUANTIZATION", "LLM_REASONING_EFFORT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        "ai_rpg_world.experiment.infrastructure.llm.litellm_client._load_dotenv_if_available", lambda: None
    )


class _Invoke:
    def __init__(self, returned: dict[str, Any] | None, *, finish_reason: str | None, reasoning_effort: str | None):
        self._returned = returned
        self._metrics = SimpleNamespace(finish_reason=finish_reason, reasoning_effort=reasoning_effort)
        self.calls: list[dict[str, Any]] = []

    def __call__(self, messages: Any, tools: Any, tool_choice: Any, **kwargs: Any) -> dict[str, Any] | None:
        self.calls.append({"tool_choice": tool_choice, **kwargs})
        kwargs["metrics_sink"].record(self._metrics)
        return self._returned


def _client(monkeypatch: pytest.MonkeyPatch, invoke: _Invoke) -> LiteLLMClient:
    client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-dummy")
    monkeypatch.setattr(client, "invoke", invoke)
    return client


class TestLiteLLMClientChooseAction:
    """LiteLLMClient.choose_action が、invoke の戻り値と計測を、Being の行動の答えに写すことを保証する。"""

    def test_tool_call_becomes_the_reply(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """invoke が返したツールの名前・引数・呼び出しの ID が、そのまま答えに入り、tool_choice は required で送る。"""
        invoke = _Invoke(
            {"name": "interact", "arguments": {"target": "金庫"}, "tool_call_id": "call_1"},
            finish_reason="tool_calls",
            reasoning_effort="high",
        )

        reply = _client(monkeypatch, invoke).choose_action([], [], reasoning_off=False)

        assert reply == ActionChoosingReply(
            tool_call=ToolCallReply(tool_name="interact", arguments={"target": "金庫"}, call_id="call_1")
        )
        assert invoke.calls[0]["tool_choice"] == "required" and invoke.calls[0]["reasoning_effort"] is None

    def test_reply_cut_off_while_reasoning_is_marked(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """考えを有効にした呼び出しが出力の上限 (length) で打ち切られ、ツールが返らなければ、その印が付く。"""
        invoke = _Invoke(None, finish_reason="length", reasoning_effort="high")

        reply = _client(monkeypatch, invoke).choose_action([], [], reasoning_off=False)

        assert reply == ActionChoosingReply(tool_call=None, cut_off_while_reasoning=True)

    def test_reasoning_off_sends_reasoning_effort_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """考えを止めて呼ぶときは reasoning_effort に none を渡し、上限で切れても打ち切りの印は付けない。"""
        invoke = _Invoke(None, finish_reason="length", reasoning_effort="none")

        reply = _client(monkeypatch, invoke).choose_action([], [], reasoning_off=True)

        assert invoke.calls[0]["reasoning_effort"] == "none" and not reply.cut_off_while_reasoning


def _failing_invoke(failure: Exception) -> Any:
    def invoke(messages: Any, tools: Any, tool_choice: Any, **kwargs: Any) -> dict[str, Any] | None:
        raise failure

    return invoke


class TestFailedCallOfChooseAction:
    """LiteLLMClient.choose_action が、LLM の呼び出しの失敗だけを Being の契約の ActionChoosingCallFailed に包み、ほかの例外は包まないことを保証する。"""

    def test_failed_llm_call_becomes_action_choosing_call_failed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """invoke が LlmApiCallException (時間切れ・429・認証など) を投げると、元の型の名前と本文を持った ActionChoosingCallFailed になる。"""
        failure = LlmApiCallException("LLM API call failed: rate limited", error_code="LLM_RATE_LIMIT")
        client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-dummy")
        monkeypatch.setattr(client, "invoke", _failing_invoke(failure))

        with pytest.raises(ActionChoosingCallFailed) as raised:
            client.choose_action([], [], reasoning_off=False)

        assert str(raised.value) == "LlmApiCallException: LLM API call failed: rate limited"
        assert raised.value.__cause__ is failure

    def test_payment_refusal_becomes_action_choosing_refused_for_payment(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """invoke が支払いの断り (LLM_PAYMENT_REQUIRED) を投げると、ActionChoosingRefusedForPayment になる。"""
        failure = LlmApiCallException("LLM API call failed: 402", error_code="LLM_PAYMENT_REQUIRED")
        client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-dummy")
        monkeypatch.setattr(client, "invoke", _failing_invoke(failure))

        with pytest.raises(ActionChoosingRefusedForPayment) as raised:
            client.choose_action([], [], reasoning_off=False)

        assert raised.value.__cause__ is failure

    def test_transient_failure_is_not_a_payment_refusal(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """invoke が 429 (LLM_RATE_LIMIT) を投げたときは、支払いの断りにしない。"""
        failure = LlmApiCallException("LLM API call failed: rate limited", error_code="LLM_RATE_LIMIT")
        client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-dummy")
        monkeypatch.setattr(client, "invoke", _failing_invoke(failure))

        with pytest.raises(ActionChoosingCallFailed) as raised:
            client.choose_action([], [], reasoning_off=False)

        assert not isinstance(raised.value, ActionChoosingRefusedForPayment)

    def test_other_exception_is_not_wrapped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """invoke が LLM の呼び出しの失敗でない例外 (KeyError) を投げると、包まずにそのまま上がる。"""
        client = LiteLLMClient(model="openai/gpt-5-mini", api_key="sk-dummy")
        monkeypatch.setattr(client, "invoke", _failing_invoke(KeyError("tool_call_id")))

        with pytest.raises(KeyError):
            client.choose_action([], [], reasoning_off=False)


class TestPromptCaptureOfChooseAction:
    """LiteLLMClient.choose_action が、書き出しの文脈を渡されたときだけ invoke に渡し、古い世界の呼び方では渡さないことを保証する。"""

    def test_without_a_context_nothing_is_passed_to_invoke(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """文脈を渡さない古い世界の呼び方では、invoke の prompt_capture_context は None のまま。"""
        invoke = _Invoke(None, finish_reason="stop", reasoning_effort=None)

        _client(monkeypatch, invoke).choose_action([], [], reasoning_off=False)

        assert invoke.calls[0]["prompt_capture_context"] is None

    def test_given_context_is_passed_to_invoke(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """文脈を渡すと、そのまま invoke に渡り、生の返事ごと書き出される。"""
        invoke = _Invoke(None, finish_reason="stop", reasoning_effort=None)
        context = object()

        _client(monkeypatch, invoke).choose_action([], [], reasoning_off=False, prompt_capture_context=context)

        assert invoke.calls[0]["prompt_capture_context"] is context
