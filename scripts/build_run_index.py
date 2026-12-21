"""新しい世界の run を横断して引く索引を作る。

索引は commit する。``var/`` の成果物は worktree と一緒に消えるので、消えたあとも
「いつ、どの commit で、何を測ったか」を残すため。作り直すときも、手元に無い run と
古い世界の run の行は消さない。

条件の記録が無い run も行にする。黙って落とすと、索引が「全部ある」ように見える。

    uv run python scripts/build_run_index.py --runs-dir var/runs

    jq -r 'select(.profile=="game_world_mine_v2_v41_thinking_capped") | .id' docs/experiments/run_index.jsonl
    jq -r '.metrics.failures_by_code.PRECONDITION // 0' docs/experiments/run_index.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ai_rpg_world.experiment.infrastructure.choice_results import DONE, REFUSED
from ai_rpg_world.experiment.infrastructure.recorded_run import NotAGameWorldRun, RecordedRun, read_recorded_run

DEFAULT_INDEX = Path("docs/experiments/run_index.jsonl")


def _metrics(run: RecordedRun) -> dict[str, Any]:
    ending = run.ending or {}
    costs = [call["metrics"].get("cost_usd") for call in run.calls]
    known_costs = [cost for cost in costs if cost is not None]
    metrics = {
        "outcome": ending.get("outcome"),
        "last_tick": ending.get("last_tick"),
        "elapsed_sec": ending.get("elapsed_sec"),
        "llm_calls": len(run.calls),
        "llm_calls_by_phase": dict(Counter(call["phase"] for call in run.calls).most_common()),
        "cost_usd": round(sum(known_costs), 6) if known_costs else None,
        "calls_without_cost": len(costs) - len(known_costs),
        "unreadable_lines": len(run.unreadable_lines),
    }
    if run.choice_results is None:
        return metrics
    choices = run.choices_by_outcome()
    refused = Counter(row["result"]["reason_code"] for row in run.choice_results if row["result"]["outcome"] == REFUSED)
    return {
        **metrics,
        "choices_by_outcome": dict(choices.most_common()),
        "action_results": choices[DONE] + choices[REFUSED],
        "action_failures": choices[REFUSED],
        "failures_by_code": dict(refused.most_common()),
    }


def _index_row(run: RecordedRun) -> dict[str, Any]:
    conditions = run.conditions or {}
    git = conditions.get("git") or {}
    settings = conditions.get("runtime_config") or {}
    resumed_from = (run.ending or {}).get("resumed_from")
    return {
        "kind": "run",
        "id": run.run_dir.name,
        "world": run.run["world"],
        "measured_at": datetime.fromtimestamp(os.path.getmtime(run.run_dir / "trace.jsonl"), tz=timezone.utc).isoformat(
            timespec="seconds"
        ),
        "conditions_recoverable": run.conditions is not None,
        "git_commit": git.get("commit"),
        "git_dirty": git.get("dirty"),
        "profile": conditions.get("profile"),
        "scenario": os.path.basename(conditions.get("scenario_path") or "") or None,
        "scenario_sha256": conditions.get("scenario_sha256"),
        "max_world_ticks": conditions.get("max_world_ticks"),
        "model": (settings.get("llm_values") or {}).get("LLM_MODEL"),
        "resumed_from": None if resumed_from is None else os.path.basename(resumed_from),
        "metrics": _metrics(run),
        "artifacts": str(run.run_dir),
    }


def build_index(runs_dir: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """読めた run の行と、新しい世界の run ではないので読まなかったディレクトリの名前を返す。"""
    rows: list[dict[str, Any]] = []
    not_read: list[str] = []
    for trace in sorted(runs_dir.glob("*/trace.jsonl")):
        try:
            rows.append(_index_row(read_recorded_run(trace.parent)))
        except NotAGameWorldRun:
            not_read.append(trace.parent.name)
    return rows, not_read


def read_index(path: Path) -> list[dict[str, Any]]:
    """索引を読む。無ければ空。"""
    if not Path(path).exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def write_index(path: Path, rows: Sequence[dict[str, Any]], *, merge: bool = False) -> list[dict[str, Any]]:
    """索引を書く。``merge`` なら既存の行を残したまま差し替える。

    **手元に無い run の行を消さない。** 索引は成果物より長く生きるためのもの
    なので、作り直しただけで過去の記録が失われては意味がない。

    Returns:
        書き込んだ全行 (id 順)。
    """
    for row in rows:
        if not row.get("id"):
            raise ValueError("index row must have an id")
    merged: dict[str, dict[str, Any]] = {}
    if merge:
        for row in read_index(path):
            if row.get("id"):
                merged[str(row["id"])] = row
    for row in rows:
        merged[str(row["id"])] = dict(row)
    # 並びを id で固定する。作り直すたびに差分が出ると、commit の diff が
    # 読めなくなる。
    ordered = [merged[key] for key in sorted(merged)]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in ordered))
    return ordered


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-dir", default="var/runs")
    parser.add_argument("--index", default=str(DEFAULT_INDEX))
    parser.add_argument(
        "--no-merge",
        action="store_true",
        help="既存の行を残さず入れ替える (通常は使わない)",
    )
    args = parser.parse_args(argv)

    rows, not_read = build_index(Path(args.runs_dir))
    written = write_index(Path(args.index), rows, merge=not args.no_merge)
    recoverable = sum(1 for r in written if r.get("conditions_recoverable"))
    print(f"索引に入れた run: {len(rows)} 件")
    if not_read:
        print(f"新しい世界の run ではないので読まなかった: {len(not_read)} 件 ({', '.join(not_read)})")
    print(f"索引の行数: {len(written)} 件 (条件を復元できる: {recoverable} 件)")
    print(f"-> {args.index}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
