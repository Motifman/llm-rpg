"""新しい世界の run が OUT に残すファイルを、本物の書き手 (PromptDatasetCaptureSink、JsonlTraceRecorder) で小さく作る。"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import (
    PromptDatasetCallContext,
    PromptDatasetCaptureSink,
)
from ai_rpg_world.experiment.infrastructure.trace_recorder import JsonlTraceRecorder

CHOOSING = "choose_action"
WRITING = "episode_writing"


def record_run(
    out: Path,
    calls: Mapping[str, str],
    results: Mapping[str, Mapping[str, Any]],
    *,
    ending: Mapping[str, Any] | None = None,
    metrics: Mapping[str, Mapping[str, Any]] | None = None,
    world: str = "game_world",
    system: str = "あなたはエイダです。",
    conditions: Mapping[str, Any] | None = MappingProxyType({"profile": "some_profile"}),
    observations: Sequence[Mapping[str, Any]] | None = None,
) -> Path:
    """``calls`` は呼び出しの id と phase。``results`` は選んだ行動の id と、その結果。``observations`` を渡さなければ、その記録が入る前の run になる。"""
    sink = PromptDatasetCaptureSink(run_dir=out, run_id=out.name, run_metadata={"world": world}, failure_policy="fail")
    for call_id, phase in calls.items():
        sink.record_call(
            context=PromptDatasetCallContext(
                llm_call_id=call_id,
                run_id=out.name,
                world_id=None,
                being_id="ada",
                player_id=1,
                persona_id="ada",
                character_name="エイダ",
                turn_index=1,
                world_tick=0,
                phase=phase,
            ),
            request_kwargs={
                "model": "stub",
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": "周囲を確認してください。"},
                ],
                "tools": [{"type": "function", "function": {"name": "speak", "parameters": {"type": "object"}}}],
            },
            response={"id": call_id},
            output={"tool": "speak"},
            metrics=(metrics or {}).get(call_id, {}),
        )
    for call_id, result in results.items():
        sink.record_turn_result(llm_call_id=call_id, run_id=out.name, world_tick=0, player_id=1, result=result)
    for row in observations or ():
        sink.record_observations(run_id=out.name, **row)
    with JsonlTraceRecorder(out / "trace.jsonl") as trace:
        trace.record("run_start", world=world)
        trace.record(
            "run_end",
            **{
                "outcome": "ROUND_LIMIT_REACHED",
                "last_tick": 1,
                "llm_calls_recorded": len(calls),
                "llm_calls_not_recorded": 0,
                "choice_results_recorded": len(results),
                "choice_results_not_recorded": 0,
                **(
                    {}
                    if observations is None
                    else {"observations_recorded": len(observations), "observations_not_recorded": 0}
                ),
                **(ending or {}),
            },
        )
    if conditions is not None:
        (out / "experiment.config.resolved.json").write_text(json.dumps(dict(conditions), ensure_ascii=False))
    return out


def change_call(out: Path, call_id: str, **changed: Any) -> None:
    """記録した呼び出し 1 行の欄を差し替える。"""
    path = out / "prompt_dataset" / "calls.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line]
    rewrite_rows(path, [{**row, **changed} if row["llm_call_id"] == call_id else row for row in rows])


def told(
    world_tick: int,
    texts: Mapping[str, str],
    *,
    action_kind: str | None = None,
    named_you: Collection[str] = (),
    **changed: Any,
) -> dict[str, Any]:
    """1 つの行為か出来事から届いた観測の 1 行。``texts`` は人の id と、その人に届いた文。時刻はどれも「1 日目」。``named_you`` は、文の中で自分が「あなた」と呼ばれた人。"""
    one = {
        "time": "1 日目",
        "route": "environment_notice",
        "sense": "ANNOUNCEMENT",
        "kind": "ACT_OR_HAPPENING",
        "stands_out": True,
        "wants_wake": True,
        **changed,
    }
    observations = [
        {"person_id": person, "text": text, "names_reader": person in named_you, **one}
        for person, text in texts.items()
    ]
    return {"world_tick": world_tick, "action_kind": action_kind, "observations": observations}


def forgotten(until_world_tick: int | None, at_world_tick: int, *, came_later: bool = False) -> dict[str, Any]:
    """エイダが、いきさつの届かないまま、3 つの出来事を忘れたことの 1 行。"""
    return {
        "person": "ada",
        "until_turn": 10,
        "experience_count": 3,
        "until_world_tick": until_world_tick,
        "at_world_tick": at_world_tick,
        "backstory_came_later": came_later,
    }


def result(outcome: str = "DONE", reason_code: str | None = None) -> dict[str, Any]:
    return {"outcome": outcome, "reason_code": reason_code, "tool": "speak"}


def rewrite_rows(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
