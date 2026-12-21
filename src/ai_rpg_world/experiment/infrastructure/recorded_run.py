from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, final

from ai_rpg_world.experiment.infrastructure.game_world_run import GAME_WORLD
from ai_rpg_world.experiment.infrastructure.llm_call_capture import CHOOSING_ACTION

PROMPT_DATASET = "prompt_dataset"

_Row = dict[str, Any]


@final
class NotAGameWorldRun(ValueError):
    pass


@final
@dataclass(frozen=True, kw_only=True)
class RecordedRun:
    """新しい世界の run 1 本が OUT に残した記録。欠けていても読めた分を持ち、欠けをどう扱うかは使う側が決める。"""

    run_dir: Path
    run: Mapping[str, Any]
    capture_status: Mapping[str, Any]
    conditions: Mapping[str, Any] | None
    calls: Sequence[_Row]
    choice_results: Sequence[_Row] | None
    system_prompts: Sequence[_Row]
    toolsets: Sequence[_Row]
    ending: Mapping[str, Any] | None
    unreadable_lines: Sequence[str]

    @property
    def run_id(self) -> str:
        return str(self.run["run_id"])

    @property
    def choosing_calls(self) -> Sequence[_Row]:
        return [call for call in self.calls if call["phase"] == CHOOSING_ACTION]

    def result_row_of(self, call: Mapping[str, Any]) -> _Row | None:
        return self._result_rows.get(call["llm_call_id"])

    @cached_property
    def _result_rows(self) -> Mapping[str, _Row]:
        return {row["llm_call_id"]: row for row in self.choice_results or ()}

    def choices_by_outcome(self) -> Counter[str]:
        return Counter(row["result"]["outcome"] for row in self.choice_results or ())


def read_recorded_run(run_dir: Path) -> RecordedRun:
    dataset = run_dir / PROMPT_DATASET
    run = _json(dataset / "run.json")
    if run is None or run.get("world") != GAME_WORLD:
        raise NotAGameWorldRun(
            f"{run_dir}: 新しい世界の run の記録ではない。古い世界の run は、タグ before-old-world-removal の道具で読む"
        )
    unreadable: list[str] = []

    def rows(name: str) -> list[_Row]:
        path = run_dir / name
        return list(_rows(path, unreadable)) if path.is_file() else []

    trace = rows("trace.jsonl")
    results = f"{PROMPT_DATASET}/turn_results.jsonl"
    return RecordedRun(
        run_dir=run_dir,
        run=run,
        capture_status=_json(dataset / "capture_status.json") or {},
        conditions=_json(run_dir / "experiment.config.resolved.json"),
        calls=rows(f"{PROMPT_DATASET}/calls.jsonl"),
        choice_results=rows(results) if (run_dir / results).is_file() else None,
        system_prompts=rows(f"{PROMPT_DATASET}/system_prompts.jsonl"),
        toolsets=rows(f"{PROMPT_DATASET}/toolsets.jsonl"),
        ending=next((event["payload"] for event in trace if event.get("kind") == "run_end"), None),
        unreadable_lines=tuple(unreadable),
    )


def _json(path: Path) -> Mapping[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _rows(path: Path, unreadable: list[str]) -> Iterator[_Row]:
    # str.splitlines は、本文の中の U+2028 などでも行を切る
    with path.open(encoding="utf-8", errors="replace") as lines:
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                row = None
            if isinstance(row, dict):
                yield row
            else:
                unreadable.append(f"{path}:{number}")
