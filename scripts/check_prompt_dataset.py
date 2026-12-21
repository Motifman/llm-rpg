"""新しい世界の run の prompt_dataset に、抜けや食い違いが無いかを検査する。"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai_rpg_world.experiment.infrastructure.choice_results import CALL_FAILED, OUTCOMES
from ai_rpg_world.experiment.infrastructure.recorded_run import NotAGameWorldRun, RecordedRun, read_recorded_run


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    errors: list[str]
    summary: dict[str, int]


def check_prompt_dataset(
    *,
    run_dirs: Iterable[Path],
    split_map_path: Path | None = None,
) -> CheckResult:
    errors: list[str] = []
    runs: list[RecordedRun] = []
    for run_dir in run_dirs:
        try:
            run = read_recorded_run(Path(run_dir))
        except NotAGameWorldRun as error:
            errors.append(str(error))
            continue
        runs.append(run)
        errors.extend(f"{run.run_dir}: {error}" for error in _errors_in(run))

    _check_unique_run_ids(runs, errors)
    if split_map_path is not None:
        _check_split_map(split_map_path, {run.run_id for run in runs}, errors)
    return CheckResult(
        ok=not errors,
        errors=errors,
        summary={
            "runs_count": len(runs),
            "calls_count": sum(len(run.calls or ()) for run in runs),
            "choice_results_count": sum(len(run.choice_results or ()) for run in runs),
        },
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run-dir",
        action="append",
        required=True,
        type=Path,
        help="新しい世界の run の OUT。複数指定可。",
    )
    parser.add_argument("--split-map", type=Path, help="run_id を split に割り当てる JSON")
    args = parser.parse_args(argv)

    result = check_prompt_dataset(run_dirs=args.run_dir, split_map_path=args.split_map)
    print(
        json.dumps(
            {"ok": result.ok, "errors": result.errors, "summary": result.summary},
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0 if result.ok else 1


def _errors_in(run: RecordedRun) -> Iterable[str]:
    yield from (f"unreadable line {line}" for line in run.unreadable_lines)
    if run.capture_status.get("run_id") != run.run_id:
        yield f"capture_status.run_id does not match run_id {run.run_id!r}"
    if run.capture_status.get("capture_incomplete") is not False:
        yield "capture_incomplete must be false"
    if run.conditions is None:
        yield "experiment.config.resolved.json is missing or unreadable"
    for name in ("calls", "system_prompts", "toolsets"):
        if getattr(run, name) is None:
            yield f"{name}.jsonl is missing"
    yield from _errors_in_the_ending(run)
    yield from _repeated(run.calls or (), "calls")
    yield from _errors_in_the_results(run)
    yield from _missing_references(run)


def _errors_in_the_ending(run: RecordedRun) -> Iterable[str]:
    if run.ending is None:
        yield "run_end is missing; the run broke off while it was being written"
        return
    if run.ending.get("outcome") == "ERROR":
        yield "the run stopped on an error"
        return
    for not_written in (
        "llm_calls_not_recorded",
        "choice_results_not_recorded",
        "observations_not_recorded",
        "aux_llm_calls_not_recorded",
    ):
        if run.ending.get(not_written):
            yield f"{not_written} is {run.ending[not_written]}"
    for field, name, rows in (
        ("llm_calls_recorded", "calls", run.calls),
        ("choice_results_recorded", "turn_results", run.choice_results),
        ("observations_recorded", "observations", run.observations),
    ):
        counted = run.ending.get(field)
        if rows is not None and counted != len(rows):
            yield f"run_end says {field} is {counted} but {name}.jsonl has {len(rows)}"
    if run.observations is None and run.ending.get("observations_recorded"):
        yield "observations.jsonl is missing"


def _errors_in_the_results(run: RecordedRun) -> Iterable[str]:
    if run.choice_results is None and run.choosing_calls:
        yield "turn_results.jsonl is missing; runs from before #2674 do not have it"
        return
    results = run.choice_results or ()
    yield from _repeated(results, "turn_results")
    for call in run.choosing_calls:
        row = run.result_row_of(call)
        if row is None:
            yield f"missing turn_result for llm_call_id {call['llm_call_id']!r}"
            continue
        for field in ("run_id", "player_id", "world_tick"):
            if row[field] != call[field]:
                yield (
                    f"turn_result for llm_call_id {call['llm_call_id']!r} has {field} {row[field]!r}, "
                    f"but its call has {call[field]!r}"
                )
    choosing = {call["llm_call_id"] for call in run.choosing_calls}
    for row in results:
        if row["result"]["outcome"] not in OUTCOMES:
            yield f"unknown outcome {row['result']['outcome']!r} for llm_call_id {row['llm_call_id']!r}"
        # 接続先に送る前に落ちた選択には、呼び出しの行が無い (D2672)
        if row["llm_call_id"] not in choosing and row["result"]["outcome"] != CALL_FAILED:
            yield f"orphan turn_result for llm_call_id {row['llm_call_id']!r}"


def _missing_references(run: RecordedRun) -> Iterable[str]:
    system_prompts = {row["system_prompt_id"] for row in run.system_prompts or ()}
    toolsets = {row["toolset_id"] for row in run.toolsets or ()}
    for call in run.calls or ():
        prompt = call["prompt"]
        for kind, known in (("system_prompt", system_prompts), ("toolset", toolsets)):
            referred = prompt[f"{kind}_id"]
            if referred is not None and referred not in known:
                yield f"missing {kind} {referred!r} referenced by call {call['llm_call_id']!r}"


def _repeated(rows: Sequence[Mapping[str, Any]], table: str) -> Iterable[str]:
    seen: set[str] = set()
    for row in rows:
        if row["llm_call_id"] in seen:
            yield f"duplicate {table}.llm_call_id: {row['llm_call_id']!r}"
        seen.add(row["llm_call_id"])


def _check_unique_run_ids(runs: Sequence[RecordedRun], errors: list[str]) -> None:
    seen: set[str] = set()
    for run in runs:
        if run.run_id in seen:
            errors.append(f"duplicate run_id: {run.run_id!r}")
        seen.add(run.run_id)


def _check_split_map(
    split_map_path: Path,
    known_run_ids: set[str],
    errors: list[str],
) -> None:
    try:
        raw = json.loads(split_map_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"{split_map_path}: {exc}")
        return
    if not isinstance(raw, dict):
        errors.append(f"{split_map_path}: split-map must be a JSON object")
        return

    assigned: dict[str, str] = {}
    for split, run_ids in raw.items():
        if not isinstance(split, str) or not split:
            errors.append(f"{split_map_path}: split names must be non-empty strings")
            continue
        if not isinstance(run_ids, list):
            errors.append(f"{split_map_path}: split {split!r} value must be array")
            continue
        for run_id in run_ids:
            if not isinstance(run_id, str) or not run_id:
                errors.append(f"{split_map_path}: run_id values must be non-empty strings")
                continue
            previous = assigned.get(run_id)
            if previous is not None:
                errors.append(f"run_id {run_id!r} appears in multiple splits")
            assigned[run_id] = split

    for run_id in sorted(set(assigned) - known_run_ids):
        errors.append(f"split-map contains unknown run_id {run_id!r}")
    for run_id in sorted(known_run_ids - set(assigned)):
        errors.append(f"run_id {run_id!r} is missing from split-map")


if __name__ == "__main__":
    raise SystemExit(main())
