"""LlmApiCallException の基底を ApplicationException から外しても、古い世界の結末が変わらない (#2599)。

古い世界には ApplicationException だけをそのまま上げる except がある。LLM の失敗がそこへ届くなら、基底を替えると結末が変わる。
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest

from ai_rpg_world.application.common.exceptions import ApplicationException
from ai_rpg_world.application.llm.services.world_llm_turn.wiring import WorldLlmWiring
from ai_rpg_world.application.llm.tool_constants import TOOL_NAME_ASSESS_SITUATION, TOOL_NAME_SPOT_GRAPH_INTERACT
from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.experiment.infrastructure.llm.llm_api_call_exception import LlmApiCallException
from tests.application.llm.services.world_llm_turn.test_truncated_output_retry import _Client, _Cut, _one_step_wiring
from tests.integration.test_being_event_handoff_runtime import _runtime, _seen
from tests.integration.test_world_runtime_current_runtime_contract import _GatedReasonFirstRuntime

_STUBS = "ai_rpg_world.application.llm.services"


def _without_random_ids(text: str) -> str:
    return re.sub(r"(reason-first-|ep_)[0-9a-f]+", r"\1*", text)


def _failure_as_before() -> Exception:
    class LlmApiCallException(ApplicationException):
        error_code = "LLM_RATE_LIMIT"

    return LlmApiCallException("down")


def _failure_now() -> Exception:
    return LlmApiCallException("down", error_code="LLM_RATE_LIMIT")


def _one_step_turn(failures: list[Any]) -> tuple[Any, Any]:
    wiring, runtime = _one_step_wiring(_Client(failures))
    return wiring.run_turn(PlayerId(1)), runtime.trace_recorder.records


def _two_step_turn(responses: list[Any]) -> tuple[Any, Any]:
    runtime = _GatedReasonFirstRuntime()
    wiring = WorldLlmWiring(runtime=runtime, observation_buffer=runtime._obs_buffer, llm_client=_Client(responses))
    for _ in range(4):
        wiring.tool_call_loop_guard.record_and_check(
            PlayerId(1), TOOL_NAME_SPOT_GRAPH_INTERACT, {"target_label": "湧水の口"}
        )
    return wiring.run_turn(PlayerId(1)), runtime.trace_recorder.records


def _writing(monkeypatch: pytest.MonkeyPatch, stub: str, failure: Exception, *, leaving: bool) -> list[Any]:
    def fail(*_: Any) -> Any:
        raise failure

    monkeypatch.setattr(f"{_STUBS}.{stub}", fail)
    runtime, recorder, being_id = _runtime()
    memory = runtime._being_short_term_memory_store.get(being_id)
    for turn in range(20):
        memory.perceive(_seen(), current_turn=turn)
    if not leaving:
        memory.end_turn(turn=20)
    runtime._being_short_term_memory_store.save(memory)
    if leaving:
        runtime.write_episodes_on_leaving()
    runtime.async_event_executor.shutdown(timeout=5)
    runtime.apply_async_results(runtime.get_player_ids()[0])
    varying = {"event_id", "latency_ms", "wall_latency_ms"}
    return sorted(
        _without_random_ids(repr((event.kind, {k: v for k, v in event.payload.items() if k not in varying})))
        for event in recorder.events
    )


class TestLlmCallFailuresEndTheSame:
    """古い世界が LLM を呼ぶどの道でも、LlmApiCallException を今の基底で投げた結末が、ApplicationException を基底にしていたときと同じになることを保証する。"""

    @pytest.mark.parametrize(
        ("turn", "responses"),
        [
            pytest.param(_one_step_turn, lambda failure: [failure], id="one_step"),
            pytest.param(_one_step_turn, lambda failure: [_Cut(), failure], id="one_step_retry"),
            pytest.param(_two_step_turn, lambda failure: [failure, failure], id="assess"),
            pytest.param(
                _two_step_turn,
                lambda failure: [
                    {"name": TOOL_NAME_ASSESS_SITUATION, "arguments": {"inner_thought": "別の手を選ぶ。"}},
                    failure,
                ],
                id="action_after_assess",
            ),
        ],
    )
    def test_choosing_fails_the_same_way(
        self, turn: Callable[[list[Any]], tuple[Any, Any]], responses: Callable[[Exception], list[Any]]
    ) -> None:
        """行動を選ぶ呼び出し (1 段、呼び直し、評価の段、評価のあとの行動の段) が落ちると、ターンは例外を外へ出さずに失敗として終わり、結果と trace が基底を替える前と同じ。"""
        before, before_trace = turn(responses(_failure_as_before()))
        now, now_trace = turn(responses(_failure_now()))

        assert now.success is False
        assert (now, _without_random_ids(repr(now_trace))) == (before, _without_random_ids(repr(before_trace)))

    @pytest.mark.parametrize(
        ("stub", "leaving", "left_in_trace"),
        [
            ("stub_backstory_completion.stub_backstory_completion", False, "WriteBackstoryHandler"),
            (
                "stub_episode_writing_completion.StubEpisodeWritingCompletion.complete_episode_writing_json",
                False,
                "WriteEpisodesHandler",
            ),
            (
                "stub_episode_writing_completion.StubEpisodeWritingCompletion.complete_episode_writing_json",
                True,
                "'outcome': 'failed'",
            ),
        ],
    )
    def test_writing_memory_fails_the_same_way(
        self, stub: str, leaving: bool, left_in_trace: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """いきさつ、範囲のエピソード、離れるときのエピソードを書く呼び出しが落ちると、例外は外へ出ず、trace に残る失敗が基底を替える前と同じ。"""
        before = _writing(monkeypatch, stub, _failure_as_before(), leaving=leaving)
        now = _writing(monkeypatch, stub, _failure_now(), leaving=leaving)

        assert any(left_in_trace in event and "LlmApiCallException" in event for event in now)
        assert now == before
