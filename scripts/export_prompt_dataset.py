"""新しい世界の run の prompt_dataset を Hugging Face datasets 用ディレクトリへ export する。"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai_rpg_world.experiment.infrastructure.llm_call_capture import CHOOSING_ACTION
from ai_rpg_world.experiment.infrastructure.recorded_run import PROMPT_DATASET, RecordedRun, read_recorded_run

_TABLE_DIRS = {
    "default": "data",
    "system_prompts": "system_prompts",
    "toolsets": "toolsets",
    "runs": "runs",
}


@dataclass(frozen=True)
class ExportSummary:
    """export 結果の行数と出力先。"""

    out_dir: Path
    turns_count: int
    system_prompts_count: int
    toolsets_count: int
    runs_count: int
    splits: tuple[str, ...]


def export_prompt_dataset(
    *,
    run_dirs: Iterable[Path],
    out_dir: Path,
    split_map_path: Path | None = None,
    include_raw: bool = True,
) -> ExportSummary:
    """複数 run の prompt_dataset を統合して Parquet dataset を生成する。"""

    run_dirs = [Path(run_dir) for run_dir in run_dirs]
    if not run_dirs:
        raise ValueError("at least one --run-dir is required")

    split_map = _load_split_map(split_map_path)
    runs = [_readable_run(run_dir) for run_dir in run_dirs]
    _validate_unique_run_ids(runs)
    turns_by_run = {run.run_id: [_turn(run, call) for call in run.calls or ()] for run in runs}

    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    turns_by_split: dict[str, list[dict[str, Any]]] = defaultdict(list)
    runs_by_split: dict[str, list[dict[str, Any]]] = defaultdict(list)
    system_rows_by_id: dict[str, dict[str, Any]] = {}
    toolset_rows_by_id: dict[str, dict[str, Any]] = {}
    system_ids_by_split: dict[str, set[str]] = defaultdict(set)
    toolset_ids_by_split: dict[str, set[str]] = defaultdict(set)

    for run in runs:
        split = _resolve_split(run.run_id, split_map)
        for turn in turns_by_run[run.run_id]:
            turns_by_split[split].append(turn)
            if turn["prompt"]["system_prompt_id"]:
                system_ids_by_split[split].add(turn["prompt"]["system_prompt_id"])
            if turn["prompt"]["toolset_id"]:
                toolset_ids_by_split[split].add(turn["prompt"]["toolset_id"])
        runs_by_split[split].append({**run.run, "source_run_dir": str(run.run_dir)})
        for row in run.system_prompts or ():
            system_rows_by_id.setdefault(row["system_prompt_id"], row)
        for row in run.toolsets or ():
            toolset_rows_by_id.setdefault(row["toolset_id"], row)

    split_names = tuple(sorted(turns_by_split))
    for split in split_names:
        _write_parquet(
            out_dir / _TABLE_DIRS["default"] / f"{split}-00000-of-00001.parquet",
            turns_by_split[split],
        )
        _write_parquet(
            out_dir / _TABLE_DIRS["system_prompts"] / f"{split}-00000-of-00001.parquet",
            [system_rows_by_id[row_id] for row_id in sorted(system_ids_by_split[split])],
        )
        _write_parquet(
            out_dir / _TABLE_DIRS["toolsets"] / f"{split}-00000-of-00001.parquet",
            [toolset_rows_by_id[row_id] for row_id in sorted(toolset_ids_by_split[split])],
        )
        _write_parquet(
            out_dir / _TABLE_DIRS["runs"] / f"{split}-00000-of-00001.parquet",
            runs_by_split[split],
        )

    if include_raw:
        _write_raw_archive(out_dir / "raw", runs)
    _write_readme(out_dir, split_names)
    _write_dataset_infos(out_dir, split_names, turns_by_split, runs_by_split)

    return ExportSummary(
        out_dir=out_dir,
        turns_count=sum(len(rows) for rows in turns_by_split.values()),
        system_prompts_count=len(system_rows_by_id),
        toolsets_count=len(toolset_rows_by_id),
        runs_count=len(runs),
        splits=split_names,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run-dir",
        action="append",
        required=True,
        type=Path,
        help="prompt_dataset/ を含む run directory。複数指定可。",
    )
    parser.add_argument("--out", required=True, type=Path, help="export 先 directory")
    parser.add_argument("--split-map", type=Path, help="run_id を split に割り当てる JSON")
    parser.add_argument(
        "--include-raw",
        choices=("true", "false"),
        default="true",
        help="raw JSONL gzip を同梱するか。",
    )
    args = parser.parse_args(argv)

    summary = export_prompt_dataset(
        run_dirs=args.run_dir,
        out_dir=args.out,
        split_map_path=args.split_map,
        include_raw=args.include_raw == "true",
    )
    print(
        json.dumps(
            {
                "out_dir": str(summary.out_dir),
                "turns_count": summary.turns_count,
                "system_prompts_count": summary.system_prompts_count,
                "toolsets_count": summary.toolsets_count,
                "runs_count": summary.runs_count,
                "splits": list(summary.splits),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


def _readable_run(run_dir: Path) -> RecordedRun:
    run = read_recorded_run(run_dir)
    if run.unreadable_lines:
        raise ValueError(f"unreadable lines: {', '.join(run.unreadable_lines)}")
    for name in ("calls", "system_prompts", "toolsets"):
        if getattr(run, name) is None:
            raise ValueError(f"{run_dir}: {name}.jsonl is missing")
    if run.choice_results is None:
        raise ValueError(f"{run_dir}: turn_results.jsonl is missing; runs from before #2674 cannot be exported")
    return run


def _turn(run: RecordedRun, call: Mapping[str, Any]) -> dict[str, Any]:
    row = run.result_row_of(call)
    if row is None and call["phase"] == CHOOSING_ACTION:
        raise ValueError(f"turn_results.jsonl missing llm_call_id={call['llm_call_id']!r}")
    return {**call, "result": None if row is None else row["result"], "turn_result": row}


def _load_split_map(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("--split-map must be a JSON object")
    result: dict[str, str] = {}
    for split, run_ids in raw.items():
        if not isinstance(split, str) or not split:
            raise ValueError("--split-map split names must be non-empty strings")
        if not isinstance(run_ids, list):
            raise ValueError("--split-map values must be arrays of run_id")
        for run_id in run_ids:
            if not isinstance(run_id, str) or not run_id:
                raise ValueError("--split-map run_id values must be non-empty strings")
            if run_id in result:
                raise ValueError(f"run_id {run_id!r} appears in multiple splits")
            result[run_id] = split
    return result


def _resolve_split(run_id: str, split_map: Mapping[str, str]) -> str:
    if not split_map:
        return "train"
    try:
        return split_map[run_id]
    except KeyError as exc:
        raise ValueError(f"run_id {run_id!r} is missing from --split-map") from exc


def _validate_unique_run_ids(runs: Iterable[RecordedRun]) -> None:
    seen: set[str] = set()
    for run in runs:
        if run.run_id in seen:
            raise ValueError(f"duplicate run_id: {run.run_id}")
        seen.add(run.run_id)


def _write_parquet(path: Path, rows: list[dict[str, Any]]) -> None:
    dataset_cls, pq = _load_export_dependencies()
    path.parent.mkdir(parents=True, exist_ok=True)
    dataset = dataset_cls.from_list([_json_stringify_nested(row) for row in rows])
    pq.write_table(dataset.data.table, path, compression="zstd")


def _load_export_dependencies() -> tuple[Any, Any]:
    try:
        import pyarrow.parquet as pq
        from datasets import Dataset
    except ImportError as exc:
        raise SystemExit(
            "prompt dataset export には optional dependency が必要です。"
            ' `uv sync --extra export` または `pip install -e ".[export]"` を実行してください。'
        ) from exc
    return Dataset, pq


def _json_stringify_nested(row: Mapping[str, Any]) -> dict[str, Any]:
    """Parquet で壊れやすい任意 JSON を文字列として保存する。

    provider response や tool schema は空 object や揺れる field を含む。dummy field を
    足すと replay 忠実性が落ちるため、可変 JSON は JSON 文字列で保持する。
    """

    converted: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, (dict, list)):
            converted[key] = json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        else:
            converted[key] = value
    return converted


def _write_raw_archive(raw_dir: Path, runs: Iterable[RecordedRun]) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    for run in runs:
        run_raw_dir = raw_dir / run.run_id
        run_raw_dir.mkdir(parents=True, exist_ok=True)
        dataset_dir = run.run_dir / PROMPT_DATASET
        shutil.copyfile(dataset_dir / "run.json", run_raw_dir / "run.json")
        for name in (
            "capture_status.json",
            "calls.jsonl",
            "turn_results.jsonl",
            "system_prompts.jsonl",
            "toolsets.jsonl",
            # この記録が入る前の run には無い
            *(() if run.observations is None else ("observations.jsonl",)),
        ):
            with (dataset_dir / name).open("rb") as src:
                with gzip.open(run_raw_dir / f"{name}.gz", "wb") as dst:
                    shutil.copyfileobj(src, dst)


def _write_readme(out_dir: Path, splits: tuple[str, ...]) -> None:
    configs = []
    for config_name, directory in _TABLE_DIRS.items():
        config = {
            "config_name": config_name,
            "data_files": [
                {
                    "split": split,
                    "path": f"{directory}/{split}-00000-of-00001.parquet",
                }
                for split in splits
            ],
        }
        configs.append(config)
    metadata = json.dumps({"configs": configs}, ensure_ascii=False, indent=2)
    text = f"""---
{metadata}
---
# llm-rpg prompt dataset

## Dataset Summary

llm-rpg の実験 run から作った LLM tool-use prompt dataset。
既定 config は `turns` 相当で、1 行が 1 LLM 呼び出しを表す。
`phase` が `choose_action` の行は行動を選んだ呼び出しで、`result` にその行動がどうなったかが入る。
ほかの行は記憶を書き起こした呼び出しで、`result` と `turn_result` は空 (null)。

## Dataset Structure

- `load_dataset(path)` または default config: `turns`
- `load_dataset(path, "system_prompts")`: system prompt 本文
- `load_dataset(path, "toolsets")`: LLM に渡した tools 配列
- `load_dataset(path, "runs")`: run 単位の provenance

join key は `run_id`、`llm_call_id`、`system_prompt_id`、`toolset_id`。
`turns.request.kwargs` の `content_ref` / `tools_ref` を sidecar と結合すると
`reconstruct_request` で replay 用 request を復元できる。
`turns` の `request` / `response` / `output` / `result` は replay 忠実性を保つため
JSON 文字列カラムとして保存している。利用時は `json.loads` で復元する。

## Limitations

sampling parameter は保存するが、モデル側の確率的な揺らぎは除去しない。
ゲーム内合成データであり、現実世界の一般対話ではない。
"""
    (out_dir / "README.md").write_text(text, encoding="utf-8")


def _write_dataset_infos(
    out_dir: Path,
    splits: tuple[str, ...],
    turns_by_split: Mapping[str, list[dict[str, Any]]],
    runs_by_split: Mapping[str, list[dict[str, Any]]],
) -> None:
    turns_features = _dataset_info_features(row for rows in turns_by_split.values() for row in rows)
    runs_features = _dataset_info_features(row for rows in runs_by_split.values() for row in rows)
    infos: dict[str, dict[str, Any]] = {}
    for config_name in _TABLE_DIRS:
        if config_name == "default":
            description = "1 row = 1 LLM call; calls that chose an action are joined with what became of it"
            features = turns_features
        elif config_name == "runs":
            description = "run provenance sidecar"
            features = runs_features
        else:
            description = f"{config_name} sidecar"
            features = None
        info: dict[str, Any] = {
            "description": description,
            "citation": "",
            "homepage": "",
            "license": "",
            "download_size": None,
            "dataset_size": None,
        }
        if features:
            info["features"] = features
        infos[config_name] = info
    (out_dir / "dataset_infos.json").write_text(
        json.dumps(infos, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _dataset_info_features(rows: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, str]]:
    """dataset_infos.json に書く簡易 features を Parquet 行から作る。

    `datasets.load_dataset()` は `dataset_infos.json` があるとそこに書かれた
    features を Parquet の実カラムへ cast する。prompt dataset に `phase` などの
    新カラムを足したとき、features 側が古いままだと読み込み時に列不一致で落ちる。
    """

    dtypes_by_key: dict[str, str] = {}
    for row in rows:
        for key, value in _json_stringify_nested(row).items():
            dtype = _dataset_info_dtype(value)
            existing = dtypes_by_key.get(key)
            if existing is None or existing == "null":
                dtypes_by_key[key] = dtype
            elif dtype == "null" or dtype == existing:
                continue
            elif "string" in (existing, dtype):
                dtypes_by_key[key] = "string"
            elif {existing, dtype} <= {"int64", "float64"}:
                dtypes_by_key[key] = "float64"
            else:
                dtypes_by_key[key] = "string"
    return {key: {"dtype": dtype, "_type": "Value"} for key, dtype in dtypes_by_key.items()}


def _dataset_info_dtype(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int) and not isinstance(value, bool):
        return "int64"
    if isinstance(value, float):
        return "float64"
    return "string"


if __name__ == "__main__":
    raise SystemExit(main())
