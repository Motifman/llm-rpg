"""出力の上限トークン数を設定で決め、主ターンと書き起こしの呼び出しに top-level の max_tokens として送り、prompt dataset の request に残すことを保証する (Issue #1595、#2562)。

thinking のトークン数は出力の上限に数えられる。mine_v1_005 では thinking のトークン数と
呼び出しの時間の相関が 0.96 で、長く考えた回が 95 秒の上限で止まった。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

from ai_rpg_world.application.llm.wiring._llm_client_factory import (
    create_llm_client_from_config,
)
from ai_rpg_world.application.llm.wiring.resolved_runtime_config import (
    ResolvedLlmRuntimeConfig,
)
from ai_rpg_world.experiment.infrastructure.llm.litellm_client import LiteLLMClient
from ai_rpg_world.experiment.infrastructure.llm.llm_api_call_exception import LlmApiCallException
from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import (
    PromptDatasetCallContext,
    PromptDatasetCaptureSink,
    reconstruct_request,
)

_COMPLETION = "ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm.completion"
_MODEL = "openrouter/deepseek/deepseek-v4.1-flash"


@pytest.fixture(autouse=True)
def isolate_litellm_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_BASE", raising=False)
    monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
    monkeypatch.setattr(
        "ai_rpg_world.experiment.infrastructure.llm.litellm_client._load_dotenv_if_available",
        lambda: None,
    )


def _model_response():
    import litellm

    return litellm.ModelResponse(
        choices=[
            {
                "message": {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "type": "function",
                            "function": {"name": "wait", "arguments": "{}"},
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ]
    )


def _sent_kwargs(client: LiteLLMClient, **invoke_kwargs) -> dict:
    with patch(_COMPLETION) as mock_completion:
        mock_completion.return_value = _model_response()
        client.invoke(messages=[{"role": "user", "content": "x"}], tools=[], **invoke_kwargs)
    return mock_completion.call_args.kwargs


class TestClientSendsTheOutputCap:
    """LiteLLMClient が出力の上限を送るかどうか。"""

    def test_configured_cap_is_sent_as_max_tokens(self) -> None:
        """max_output_tokens=4096 で作ったクライアントは、主ターンの呼び出しに max_tokens=4096 を送る。"""
        client = LiteLLMClient(model=_MODEL, api_key="sk-x", reasoning_effort="minimal", max_output_tokens=4096)

        kwargs = _sent_kwargs(client)

        assert kwargs["max_tokens"] == 4096

    def test_cap_is_not_sent_when_unset(self) -> None:
        """max_output_tokens を渡さないと、max_tokens の欄を送らない。従来の run と同じ要求になる。"""
        client = LiteLLMClient(model=_MODEL, api_key="sk-x", reasoning_effort="minimal")

        kwargs = _sent_kwargs(client)

        assert "max_tokens" not in kwargs

    def test_cap_does_not_replace_the_reasoning_effort(self) -> None:
        """上限を送っても、reasoning の effort は extra_body にそのまま載る。effort と同時に送れない reasoning.max_tokens は使わない。"""
        client = LiteLLMClient(model=_MODEL, api_key="sk-x", reasoning_effort="minimal", max_output_tokens=4096)

        kwargs = _sent_kwargs(client)

        assert kwargs["extra_body"]["reasoning"] == {"effort": "minimal"}

    def test_cap_passes_litellm_param_check_for_unlisted_model(self) -> None:
        """LiteLLM のモデル表に無いモデルでも、max_tokens は送信前の引数検査を通り、送る値に残る。"""
        from litellm.utils import get_optional_params

        client = LiteLLMClient(model=_MODEL, api_key="sk-x", reasoning_effort="minimal", max_output_tokens=4096)
        kwargs = _sent_kwargs(client)

        optional_params = get_optional_params(
            model="deepseek/deepseek-v4.1-flash",
            custom_llm_provider="openrouter",
            max_tokens=kwargs["max_tokens"],
        )

        assert optional_params["max_tokens"] == 4096

    @pytest.mark.parametrize("value", [0, -1])
    def test_non_positive_cap_is_rejected(self, value: int) -> None:
        """1 未満の上限は作る時点で ValueError にする。0 を「送らない」と読むと、設定の誤りが静かに消える。"""
        with pytest.raises(ValueError, match="max_output_tokens"):
            LiteLLMClient(model=_MODEL, api_key="sk-x", max_output_tokens=value)


class TestPromptDatasetKeepsTheCap:
    """送った上限が prompt dataset の request に残るか。"""

    def test_calls_jsonl_request_has_the_sent_cap(self, tmp_path) -> None:
        """上限を送った呼び出しは、calls.jsonl の request.kwargs に max_tokens の値が残る。"""
        sink = PromptDatasetCaptureSink(run_dir=tmp_path, run_id="run1", run_metadata={})
        context = PromptDatasetCallContext(
            llm_call_id="call-1",
            run_id="run1",
            world_id=1,
            being_id="being_w1_p1",
            player_id=1,
            persona_id="persona:sha256:test",
            character_name="ハル",
            turn_index=1,
            world_tick=1,
            phase="one_step",
        )
        client = LiteLLMClient(model=_MODEL, api_key="sk-x", reasoning_effort="minimal", max_output_tokens=4096)

        _sent_kwargs(client, prompt_capture_context=SimpleNamespace(sink=sink, context=context))

        rows = [json.loads(line) for line in (tmp_path / "prompt_dataset" / "calls.jsonl").read_text().splitlines()]
        assert rows[0]["request"]["kwargs"]["max_tokens"] == 4096


_WRITING_METHODS = ["complete_episode_writing_json", "complete_short_term_summary_json"]


def _json_response() -> Any:
    import litellm

    return litellm.ModelResponse(
        choices=[{"message": {"role": "assistant", "content": '{"ok": true}'}, "finish_reason": "stop"}]
    )


def _write(client: LiteLLMClient, method: str, **kwargs: Any) -> dict[str, Any]:
    with patch(_COMPLETION, return_value=_json_response()) as mock_completion:
        getattr(client, method)(
            [{"role": "system", "content": "JSON で書く"}, {"role": "user", "content": "x"}], **kwargs
        )
    return mock_completion.call_args.kwargs


@pytest.mark.parametrize("method", _WRITING_METHODS)
class TestWritingCallsSendTheOutputCap:
    """エピソードといきさつの書き起こしが、主ターンと同じ出力の上限を送るかどうか (#2562)。"""

    def test_configured_cap_is_sent_as_max_tokens(self, method: str) -> None:
        """max_output_tokens=4096 で作ったクライアントは、書き起こしの呼び出しにも max_tokens=4096 を送る。"""
        client = LiteLLMClient(model=_MODEL, api_key="sk-x", max_output_tokens=4096)

        assert _write(client, method)["max_tokens"] == 4096

    def test_cap_is_not_sent_when_unset(self, method: str) -> None:
        """max_output_tokens を渡さないと、書き起こしの呼び出しに max_tokens の欄を送らない。"""
        client = LiteLLMClient(model=_MODEL, api_key="sk-x")

        assert "max_tokens" not in _write(client, method)

    def test_thinking_stays_off_with_the_cap(self, method: str) -> None:
        """主ターンの思考の強さが low で上限を送るときも、書き起こしの呼び出しは思考を止める指定のまま送る。"""
        client = LiteLLMClient(model=_MODEL, api_key="sk-x", reasoning_effort="low", max_output_tokens=4096)

        extra_body = _write(client, method)["extra_body"]

        assert extra_body["reasoning"]["effort"] == "none"
        assert extra_body["thinking"] == {"type": "disabled"}


@pytest.mark.parametrize("method", _WRITING_METHODS)
class TestPromptDatasetKeepsTheSentWritingRequest:
    """書き起こしの行の request が、実際に送った引数と同じになるか (#2562)。"""

    _KEY = "sk-secret-for-this-test"

    def _client(self) -> LiteLLMClient:
        return LiteLLMClient(
            model=_MODEL,
            api_key=self._KEY,
            api_base="https://openrouter.ai/api/v1",
            openrouter_provider="DeepInfra",
            max_output_tokens=4096,
        )

    def _capture(self, run_dir: Path) -> Any:
        context = PromptDatasetCallContext(
            llm_call_id="call-1",
            run_id="run1",
            world_id=None,
            being_id="gen",
            player_id=1,
            persona_id="gen",
            character_name="ゲン",
            turn_index=1,
            world_tick=1,
            phase="episode_writing",
        )
        return SimpleNamespace(
            sink=PromptDatasetCaptureSink(run_dir=run_dir, run_id="run1", run_metadata={}), context=context
        )

    def test_recorded_request_equals_what_was_sent_without_the_key(self, tmp_path: Path, method: str) -> None:
        """書き起こしの行から戻した要求は、送った引数から api_key を除いたものと一致する。記録係が足す空の tools と、伏せる api_base だけが違う。"""
        sent = _write(self._client(), method, prompt_capture_context=self._capture(tmp_path))

        dataset = tmp_path / "prompt_dataset"
        (row,) = map(json.loads, (dataset / "calls.jsonl").read_text().splitlines())
        prompts = map(json.loads, (dataset / "system_prompts.jsonl").read_text().splitlines())
        toolsets = map(json.loads, (dataset / "toolsets.jsonl").read_text().splitlines())
        recorded = reconstruct_request(
            row, {p["system_prompt_id"]: p for p in prompts}, {t["toolset_id"]: t for t in toolsets}
        )
        assert recorded["max_tokens"] == 4096
        assert {k: v for k, v in recorded.items() if k not in ("tools", "api_base")} == {
            k: v for k, v in sent.items() if k not in ("api_key", "api_base")
        }

    def test_failed_call_keeps_the_sent_request(self, tmp_path: Path, method: str) -> None:
        """呼び出しが例外で落ちても、その行の request.kwargs に、送った上限と思考を止める指定が残る。"""
        capture = self._capture(tmp_path)
        with patch(_COMPLETION, side_effect=ValueError("boom")), pytest.raises(LlmApiCallException):
            getattr(self._client(), method)([{"role": "user", "content": "x"}], prompt_capture_context=capture)

        (row,) = [json.loads(line) for line in (tmp_path / "prompt_dataset" / "calls.jsonl").read_text().splitlines()]
        assert row["request"]["kwargs"]["max_tokens"] == 4096
        assert row["request"]["kwargs"]["extra_body"]["reasoning"]["effort"] == "none"

    def test_api_key_is_in_no_dataset_file(self, tmp_path: Path, method: str) -> None:
        """送った引数に入っている API キーの文字列は、prompt_dataset のどのファイルにも現れない。"""
        sent = _write(self._client(), method, prompt_capture_context=self._capture(tmp_path))

        assert sent["api_key"] == self._KEY
        files = [path for path in (tmp_path / "prompt_dataset").rglob("*") if path.is_file()]
        assert "calls.jsonl" in {path.name for path in files}
        assert [path.name for path in files if self._KEY in path.read_text(encoding="utf-8")] == []


class TestRuntimeConfigCarriesTheCap:
    """profile の runtime_config の LLM_MAX_OUTPUT_TOKENS が、クライアントまで届くか。"""

    def test_key_resolves_to_the_config(self) -> None:
        """LLM_MAX_OUTPUT_TOKENS="4096" は llm_max_output_tokens=4096 に解決される。"""
        cfg = ResolvedLlmRuntimeConfig.from_mapping(values={"LLM_MAX_OUTPUT_TOKENS": "4096"})

        assert cfg.llm_max_output_tokens == 4096

    def test_unset_key_resolves_to_none(self) -> None:
        """LLM_MAX_OUTPUT_TOKENS を書かない profile は llm_max_output_tokens=None になり、上限を送らない。"""
        cfg = ResolvedLlmRuntimeConfig.from_mapping(values={})

        assert cfg.llm_max_output_tokens is None

    @pytest.mark.parametrize("raw", ["0", "-5", "many"])
    def test_invalid_key_fails_fast(self, raw: str) -> None:
        """1 未満や整数でない値は、run を始める前に ValueError で止める (design_decisions #10)。"""
        with pytest.raises(ValueError, match="LLM_MAX_OUTPUT_TOKENS="):
            ResolvedLlmRuntimeConfig.from_mapping(values={"LLM_MAX_OUTPUT_TOKENS": raw})

    def test_factory_passes_the_cap_to_the_litellm_client(self) -> None:
        """litellm のクライアントを組むとき、設定の上限がクライアントに渡り、呼び出しで送られる。"""
        cfg = ResolvedLlmRuntimeConfig.from_mapping(
            values={
                "LLM_CLIENT": "litellm",
                "LLM_MODEL": _MODEL,
                "LLM_MAX_OUTPUT_TOKENS": "4096",
            }
        )
        with patch.dict("os.environ", {"OPENAI_API_KEY": "sk-x"}):
            client = create_llm_client_from_config(cfg)

            kwargs = _sent_kwargs(client)

        assert kwargs["max_tokens"] == 4096
