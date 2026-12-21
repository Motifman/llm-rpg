"""LLM に送る引数と残す記録を固定する (#2599)。

LLM のクライアントと記録係を古い側から移すあいだ、移す前のコードで作った期待値 (llm_requests_and_records.json) と比べる。
差し替えは litellm と dotenv のモジュールそのものに掛けるので、クライアントの置き場所が変わっても効く。
"""

from __future__ import annotations

import concurrent.futures
import dataclasses
import json
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import dotenv
import litellm
import pytest

from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.game_world_run import aux_call_payload, game_world_writers
from ai_rpg_world.experiment.infrastructure.llm.aux_llm_call import AuxLlmCall
from ai_rpg_world.experiment.infrastructure.llm.litellm_client import LiteLLMClient
from ai_rpg_world.experiment.infrastructure.llm.litellm_client_settings import LiteLlmClientSettings
from ai_rpg_world.experiment.infrastructure.llm.llm_api_call_exception import LlmApiCallException
from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import (
    PromptDatasetCallContext,
    PromptDatasetCaptureSink,
)
from ai_rpg_world.experiment.infrastructure.llm_call_capture import (
    CapturedActionChoosing,
    CapturedEpisodeWriting,
    CountedPromptSink,
    LlmCallCapture,
    LlmCallLabel,
    PromptCapture,
    captured_backstory_writing,
    labeled,
)
from ai_rpg_world.game_world.domain.value_object import PersonId

_EXPECTED = json.loads((Path(__file__).parent / "llm_requests_and_records.json").read_text(encoding="utf-8"))
_PROFILES = Path(__file__).parents[3] / "data" / "experiment_profiles"
_CHANGED = "settings_the_profiles_leave_out"
_OLD_WORLD = "memory_jev_mine_v1_v41_thinking_capped_being_memory"
#: 古い世界の本命の run の設定。
_OLD_WORLD_VALUES = {
    "BEING_EPISODE_INDEX_LIMIT": 10,
    "BEING_EPISODE_RECALL_MAX_HANDLES": 3,
    "LLM_CLIENT": "litellm",
    "LLM_IDLE_TIMEOUT_TICKS": 6,
    "LLM_MAX_OUTPUT_TOKENS": 4096,
    "LLM_MODEL": "openrouter/deepseek/deepseek-v4.1-flash",
    "LLM_REASONING_EFFORT": "low",
    "LLM_TURN_PARALLEL_WORKERS": 2,
    "OPENAI_API_BASE": "https://openrouter.ai/api/v1",
    "OPENROUTER_PROVIDER": "DeepInfra",
    "PROMPT_DATASET_CAPTURE_FAILURE_POLICY": "warn",
    "SCENARIO_RANDOM_SEED": 42,
    "TYPED_JUDGMENT_LOOP_DIAGNOSIS_ENABLED": True,
    "TYPED_JUDGMENT_PROVIDER": "jev",
}
_CHANGED_CASES = ["choosing", "choosing_rate_limited"]
_CHANGED_CONFIG = {
    "LLM_CLIENT": "litellm",
    "LLM_REQUEST_TIMEOUT_SECONDS": "45",
    "LLM_WALL_TIME_CAP_SECONDS": "30",
    "LLM_RATE_LIMIT_RETRY_ATTEMPTS": "2",
    "LLM_RATE_LIMIT_RETRY_BASE_SLEEP": "0.5",
    "OPENROUTER_QUANTIZATION": "fp8",
}
_MESSAGES = [
    {"role": "system", "content": "あなたはゲン、坑夫です。"},
    {"role": "user", "content": "【現在の状況】坑口にいる。"},
]
_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "speak",
            "description": "話す",
            "parameters": {"type": "object", "properties": {"content": {"type": "string"}}, "required": ["content"]},
        },
    }
]


def _reply(message: dict[str, Any], finish_reason: str) -> litellm.ModelResponse:
    return litellm.ModelResponse(
        id="reply-1",
        created=1,
        model="answered-model",
        choices=[
            {"index": 0, "finish_reason": finish_reason, "message": {"role": "assistant", "content": None, **message}}
        ],
        usage={
            "prompt_tokens": 100,
            "completion_tokens": 10,
            "total_tokens": 110,
            "prompt_tokens_details": {"cached_tokens": 80},
            "completion_tokens_details": {"reasoning_tokens": 4},
            "cost": 0.0012,
        },
    )


def _one_move(**_: Any) -> litellm.ModelResponse:
    call = {"id": "call_1", "type": "function", "function": {"name": "speak", "arguments": '{"content": "ふむ"}'}}
    return _reply({"tool_calls": [call]}, "tool_calls")


def _cut_off(**_: Any) -> litellm.ModelResponse:
    return _reply({}, "length")


def _json_object(**_: Any) -> litellm.ModelResponse:
    return _reply({"content": '前置き {"episodes": []} 後置き'}, "stop")


def _broken_json(**_: Any) -> litellm.ModelResponse:
    return _reply({"content": "書けませんでした"}, "stop")


def _rate_limited(**_: Any) -> litellm.ModelResponse:
    raise litellm.RateLimitError("shared pool is full", llm_provider="openrouter", model="m")


def _wrong_key(**_: Any) -> litellm.ModelResponse:
    raise litellm.AuthenticationError("bad key", llm_provider="openrouter", model="m")


class _Seen:
    """1 回の場合で、外へ出ていったものと残ったもの。"""

    def __init__(self, out: Path) -> None:
        self._out = out
        self.requests: list[dict[str, Any]] = []
        self.slept: list[float] = []
        self.wall_caps: list[float | None] = []
        self.aux_calls: list[dict[str, Any]] = []
        self.metrics: list[dict[str, Any]] = []
        self.result: Any = None

    def record(self, kept: Any) -> None:
        if isinstance(kept, AuxLlmCall):
            self.aux_calls.append(aux_call_payload(kept))
        else:
            self.metrics.append(dataclasses.asdict(kept))

    def told(self, call: Callable[[], Any]) -> None:
        try:
            self.result = call()
        except Exception as error:
            self.result = {
                "raised": type(error).__name__,
                "text": str(error),
                "error_code": getattr(error, "error_code", None),
                "caused_by": type(error.cause if isinstance(error, LlmApiCallException) else error.__cause__).__name__,
            }
        if dataclasses.is_dataclass(self.result) and not isinstance(self.result, type):
            self.result = dataclasses.asdict(self.result)

    def as_json(self) -> dict[str, Any]:
        kept = {
            path.name: [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            for path in sorted((self._out / "prompt_dataset").glob("*.jsonl"))
        }
        seen = {
            "requests": self.requests,
            "slept": self.slept,
            "wall_caps": self.wall_caps,
            "result": self.result,
            "aux_calls": self.aux_calls,
            "metrics": self.metrics,
            "prompt_dataset": kept,
        }
        return _without_clock_and_new_ids(json.loads(json.dumps(seen, ensure_ascii=False)))


def _without_clock_and_new_ids(value: Any) -> Any:
    if isinstance(value, dict):
        varying = {"timestamp_utc", "wall_latency_ms", "tps", "llm_call_id", "first_seen_llm_call_id"}
        return {k: "*" if k in varying else _without_clock_and_new_ids(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_without_clock_and_new_ids(v) for v in value]
    return value


@contextmanager
def _outside_replaced(seen: _Seen, answer: Callable[..., Any]) -> Iterator[None]:
    waited = concurrent.futures.Future.result

    def completion(**kwargs: Any) -> Any:
        seen.requests.append(json.loads(json.dumps(kwargs)))
        return answer(**kwargs)

    def result(future: Any, timeout: float | None = None) -> Any:
        seen.wall_caps.append(timeout)
        return waited(future, timeout)

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(dotenv, "load_dotenv", lambda *_, **__: False)
        patched.setenv("OPENAI_API_KEY", "test-key")
        patched.setattr(litellm, "completion", completion)
        patched.setattr(time, "sleep", seen.slept.append)
        patched.setattr(concurrent.futures.Future, "result", result)
        yield


def _runtime_config(profile: str | None) -> dict[str, str]:
    if profile is None:
        return {"LLM_CLIENT": "litellm"}
    if profile == _CHANGED:
        return _CHANGED_CONFIG
    values = (
        _OLD_WORLD_VALUES
        if profile == _OLD_WORLD
        else json.loads((_PROFILES / f"{profile}.json").read_text(encoding="utf-8"))["runtime_config"]
    )
    return {key: ("1" if value else "0") if isinstance(value, bool) else str(value) for key, value in values.items()}


_NEW_WORLD_CASES: Mapping[str, tuple[str, Callable[..., Any]]] = {
    "choosing": ("choose", _one_move),
    "choosing_cut_off": ("choose", _cut_off),
    "choosing_again_without_thinking": ("choose_again", _one_move),
    "choosing_rate_limited": ("choose", _rate_limited),
    "choosing_wrong_key": ("choose", _wrong_key),
    "writing_episodes": ("episodes", _json_object),
    "writing_episodes_broken": ("episodes", _broken_json),
    "writing_episodes_rate_limited": ("episodes", _rate_limited),
    "writing_backstory": ("backstory", _json_object),
}


def _in_the_new_world(profile: str | None, case: str, out: Path) -> dict[str, Any]:
    purpose, answer = _NEW_WORLD_CASES[case]
    seen = _Seen(out)
    capture = LlmCallCapture()
    with _outside_replaced(seen, answer):
        writers = game_world_writers(GameWorldPlaySettings.from_runtime_config(_runtime_config(profile)), capture)
        assert writers.aux_calls is not None
        writers.aux_calls.forward_to(seen.record)
        sink = PromptDatasetCaptureSink(run_dir=out, run_id="run", run_metadata={}, failure_policy="fail")
        capture.attach(CountedPromptSink(sink), "run")
        client: Any = writers.action_choosing
        calls: dict[str, Callable[[], Any]] = {
            "choose": lambda: CapturedActionChoosing(client, capture).choose_action(
                _MESSAGES, _TOOLS, reasoning_off=False
            ),
            "choose_again": lambda: CapturedActionChoosing(client, capture).choose_action(
                _MESSAGES, _TOOLS, reasoning_off=True
            ),
            "episodes": lambda: CapturedEpisodeWriting(client, capture).complete_episode_writing_json(_MESSAGES),
            "backstory": lambda: captured_backstory_writing(client, capture)(_MESSAGES),
        }
        with labeled(LlmCallLabel(PersonId("gen"), "ゲン", 1, BeingId("being-gen"), 3, purpose)):
            seen.told(calls[purpose])
    return seen.as_json()


_OLD_WORLD_CASES: Mapping[str, tuple[str, Callable[..., Any]]] = {
    "choosing": ("invoke", _one_move),
    "choosing_rate_limited": ("invoke", _rate_limited),
    "assessing_without_thinking": ("assess", _one_move),
    "writing_episodes": ("episodes", _json_object),
    "writing_backstory_broken": ("backstory", _broken_json),
}


def _called_as_the_old_world_did(profile: str | None, case: str, out: Path) -> dict[str, Any]:
    purpose, answer = _OLD_WORLD_CASES[case]
    seen = _Seen(out)
    with _outside_replaced(seen, answer):
        settings = LiteLlmClientSettings.from_runtime_config(_runtime_config(profile))
        client = LiteLLMClient.from_settings(settings, aux_call_sink=seen)
        context = PromptCapture(
            sink=PromptDatasetCaptureSink(run_dir=out, run_id="run", run_metadata={}),
            context=PromptDatasetCallContext(
                llm_call_id="call",
                run_id="run",
                world_id=1,
                being_id="being-gen",
                player_id=1,
                persona_id="gen",
                character_name="ゲン",
                turn_index=1,
            ),
        )
        calls: dict[str, Callable[[], Any]] = {
            "invoke": lambda: client.invoke(
                _MESSAGES,
                _TOOLS,
                "required",
                metrics_sink=seen,
                prompt_capture_context=context,
                session_id="session",
            ),
            "assess": lambda: client.invoke(
                _MESSAGES,
                _TOOLS,
                {"type": "function", "function": {"name": "speak"}},
                metrics_sink=seen,
                reasoning_effort="none",
                prompt_capture_context=context,
                call_phase="assess_phase",
            ),
            "episodes": lambda: client.complete_episode_writing_json(_MESSAGES, prompt_capture_context=context),
            "backstory": lambda: client.complete_short_term_summary_json(_MESSAGES, prompt_capture_context=context),
        }
        seen.told(calls[purpose])
    return seen.as_json()


class TestLlmRequestsAndRecordsStayTheSame:
    """実験の profile で組んだ LLM のクライアントが、litellm に渡す引数・待つ長さ・返す値・prompt_dataset と費用の記録を、移す前のコードと同じに保つことを保証する。"""

    @pytest.mark.parametrize("case", sorted(_NEW_WORLD_CASES))
    @pytest.mark.parametrize(
        "profile", ["game_world_mine_v2_v41_thinking_capped", "game_world_station_v2_v41_thinking_capped", None]
    )
    def test_new_world_sends_and_records_the_same(self, profile: str | None, case: str, tmp_path: Path) -> None:
        """廃坑の山村と観測所の profile、LLM の鍵を 1 つも書かない設定のどれでも、行動を選ぶ・書き起こす・失敗する呼び出しの送る引数と記録が、移す前と同じ。"""
        assert _in_the_new_world(profile, case, tmp_path) == _EXPECTED["new_world"][str(profile)][case]

    @pytest.mark.parametrize("case", sorted(_OLD_WORLD_CASES))
    @pytest.mark.parametrize("profile", [_OLD_WORLD, None])
    def test_arguments_only_the_old_world_passed_send_and_record_the_same(
        self, profile: str | None, case: str, tmp_path: Path
    ) -> None:
        """古い世界の本命の run の設定と、LLM の鍵を 1 つも書かない設定のどちらでも、古い世界だけが渡していた引数 (会話の ID、ツールの名指し、段階の名前) を付けた呼び出しと書き起こしの、送る引数と記録が、移す前と同じ。"""
        assert _called_as_the_old_world_did(profile, case, tmp_path) == _EXPECTED["old_world"][str(profile)][case]

    @pytest.mark.parametrize("case", _CHANGED_CASES)
    def test_new_world_passes_the_settings_the_profiles_leave_out(self, case: str, tmp_path: Path) -> None:
        """時間切れ、打ち切りの上限、呼び直しの回数と間隔、量子化の指定を既定と違う値にすると、新しい世界の呼び出しがその値で送り、待ち、呼び直す。"""
        assert _in_the_new_world(_CHANGED, case, tmp_path) == _EXPECTED["new_world"][_CHANGED][case]

    @pytest.mark.parametrize("case", _CHANGED_CASES)
    def test_called_as_the_old_world_did_passes_the_settings_the_profiles_leave_out(
        self, case: str, tmp_path: Path
    ) -> None:
        """時間切れ、打ち切りの上限、呼び直しの回数と間隔、量子化の指定を既定と違う値にすると、古い世界と同じ引数の呼び出しもその値で送り、待ち、呼び直す。"""
        assert _called_as_the_old_world_did(_CHANGED, case, tmp_path) == _EXPECTED["old_world"][_CHANGED][case]
