"""create_world_runtime が組んだ記憶の部品の LLM クライアントが、呼び出しを runtime の trace へ aux_llm_call として届けることを保証する (#1617)。"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from tests.runtime_config_helpers import runtime_config

from ai_rpg_world.application.trace import TraceEventKind

_REPO = Path(__file__).resolve().parents[3]
_SCENARIO = _REPO / "data" / "scenarios" / "forbidden_library_demo.json"
_FACTORIES = frozenset(
    {
        "create_llm_client_from_config",
        "create_typed_judgment_port_from_config",
        "LiteLLMClient",
        "from_settings",
    }
)


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "ai_rpg_world.experiment.infrastructure.llm.litellm_client._load_dotenv_if_available",
        lambda: None,
    )


class _Recorder:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def record(self, kind: str, *, tick: int | None = None, player_id: int | None = None, **payload: Any) -> None:
        self.events.append((kind, payload))


def _runtime_with_recorder(**config_overrides: Any) -> tuple[Any, _Recorder]:
    from ai_rpg_world.application.world_runtime.world_runtime import create_world_runtime

    config = runtime_config(
        llm_client_kind="litellm",
        llm_api_key="sk-test",
        **config_overrides,
    )
    runtime = create_world_runtime(_SCENARIO, config=config)
    recorder = _Recorder()
    runtime.set_trace_recorder(recorder)
    return runtime, recorder


def _json_response() -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=2, cost=0.0001),
    )


def _backstory_completion(runtime: Any) -> Any:
    from ai_rpg_world.being.application.handlers.write_backstory_handler import WriteBackstoryHandler

    dispatcher = runtime._being_short_term_memory_store._handoff.__self__
    handler = next(
        r.handler.handler
        for r in dispatcher._after_commit
        if isinstance(getattr(r.handler, "handler", None), WriteBackstoryHandler)
    )
    return handler._write._writer._complete_json


def _episode_completion(runtime: Any) -> Any:
    writer = runtime._player_episode_writing._write_episodes._write_episodes._writer
    return writer._completion.complete_episode_writing_json


def _aux_components(recorder: _Recorder) -> list[str]:
    return [p["component"] for kind, p in recorder.events if kind == TraceEventKind.AUX_LLM_CALL]


class TestNewMemoryComponentsReachTheRuntimeTrace:
    """新しい記憶の部品 (いきさつ、エピソードの書き起こし) の呼び出しが runtime の trace に届くことを保証する。"""

    def test_backstory_writing_call_is_traced_as_short_term_summary(self) -> None:
        """Being の短期記憶のいきさつを書く処理が LLM を呼ぶと、runtime の recorder に component=short_term_summary の aux_llm_call が 1 件届く。"""
        runtime, recorder = _runtime_with_recorder()
        complete_json = _backstory_completion(runtime)

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _json_response()
            complete_json([{"role": "user", "content": "x"}])

        assert _aux_components(recorder) == ["short_term_summary"]

    def test_episode_writing_call_is_traced_as_episode_writing(self) -> None:
        """エピソードの書き起こしが LLM を呼ぶと、runtime の recorder に component=episode_writing の aux_llm_call が 1 件届く。"""
        runtime, recorder = _runtime_with_recorder()
        complete_json = _episode_completion(runtime)

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _json_response()
            complete_json([{"role": "user", "content": "x"}])

        assert _aux_components(recorder) == ["episode_writing"]

    def test_configured_output_cap_is_sent_by_both_writings(self) -> None:
        """llm_max_output_tokens=4096 で組んだ runtime は、いきさつとエピソードの書き起こしのどちらにも max_tokens=4096 を送る (#2562)。"""
        runtime, _ = _runtime_with_recorder(llm_max_output_tokens=4096)

        with patch("ai_rpg_world.experiment.infrastructure.llm.litellm_client.litellm") as m_litellm:
            m_litellm.completion.return_value = _json_response()
            _backstory_completion(runtime)([{"role": "user", "content": "x"}])
            _episode_completion(runtime)([{"role": "user", "content": "x"}])

        assert [call.kwargs["max_tokens"] for call in m_litellm.completion.call_args_list] == [4096, 4096]


class TestEveryProductionClientIsGivenTheSink:
    """src の中で LLM クライアントと Jev を組む箇所が、記録先を渡し忘れていないことを保証する。"""

    def test_every_factory_call_in_src_passes_aux_call_sink(self) -> None:
        """src 配下で LiteLLMClient を直接か from_settings で組む所と、create_llm_client_from_config / create_typed_judgment_port_from_config の呼び出しは、すべて aux_call_sink= を渡す。"""
        calls: list[str] = []
        missing: list[str] = []
        for path in sorted((_REPO / "src").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                if name not in _FACTORIES:
                    continue
                where = f"{path.relative_to(_REPO)}:{node.lineno}"
                calls.append(where)
                if not any(k.arg == "aux_call_sink" for k in node.keywords):
                    missing.append(where)

        assert len(calls) >= 5
        assert missing == []
