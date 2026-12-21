#!/usr/bin/env python3
"""シナリオの run を 1 本回す入口。profile か設定 JSON を読み、新しい世界 (game_world) へ渡す。

使い方::

    make experiment EXPERIMENT_PROFILE=<profile> OUT=var/runs/<run_id>
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
for p in (_REPO_ROOT, _REPO_ROOT / "src"):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

from scripts.run_game_world_experiment import run_game_world  # noqa: E402

from ai_rpg_world.experiment.infrastructure.game_world_run import GAME_WORLD  # noqa: E402

_EXPERIMENT_PROFILE_DIR = _REPO_ROOT / "data" / "experiment_profiles"


def _load_dotenv_safe() -> None:
    """.env を best-effort で読み込む (失敗しても黙って続行)。"""
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv()
    except Exception:
        pass


def _json_config_value(value: Any) -> str:
    """profile の JSON 値を既存 resolver に渡せる文字列へ変換する。"""
    if isinstance(value, bool):
        return "1" if value else "0"
    if value is None:
        return ""
    return str(value)


def _load_experiment_config_source(
    *,
    profile: str | None,
    config_path: Path | None,
) -> tuple[dict[str, Any], Path | None]:
    """実験設定 source JSON を読む。未指定なら空設定。"""
    if profile and config_path is not None:
        raise ValueError("--profile and --experiment-config are mutually exclusive")
    if profile:
        path = _EXPERIMENT_PROFILE_DIR / f"{profile}.json"
    else:
        path = config_path
    if path is None:
        return {}, None
    if not path.exists():
        raise FileNotFoundError(f"experiment config not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"experiment config must be a JSON object: {path}")
    return data, path


def _runtime_config_mapping_from_source(
    config_source: Mapping[str, Any],
) -> dict[str, str]:
    """source config の runtime_config セクションを resolver 用 mapping にする。

    ここでは process env に書き戻さない。profile/config 使用時の実験設定は
    この mapping → ResolvedLlmRuntimeConfig の 1 経路だけにする。
    """
    values = config_source.get("runtime_config", {})
    if values is None:
        values = {}
    if not isinstance(values, dict):
        raise ValueError("experiment config field 'runtime_config' must be an object")
    rendered_values: dict[str, str] = {}
    for key, value in values.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("experiment config runtime_config keys must be non-empty strings")
        rendered_values[key] = _json_config_value(value)
    return rendered_values


# 外した実験設定の欄。書かれていたら、黙って無視せず起動前に止める。
_REMOVED_CONFIG_FIELDS = {
    "snapshot_load_mode": (
        "記憶だけを持ち越して世界を最初からやり直す replay は外しました (design_decisions D1514 の「その後」)。"
        "止めた run の続きは --resume-from で回し、いつも世界も記憶も続きから始めます"
    ),
}


def _reject_removed_config_fields(config_source: Mapping[str, Any]) -> None:
    for field, reason in _REMOVED_CONFIG_FIELDS.items():
        if field in config_source:
            raise ValueError(f"experiment config field {field!r} is no longer supported: {reason}")


def main(argv: list[str] | None = None) -> int:
    _load_dotenv_safe()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    parser = argparse.ArgumentParser(description="Play one game world scenario and leave its records in OUT")
    parser.add_argument(
        "--scenario",
        type=Path,
        default=None,
        help="Path to scenario YAML (e.g. data/scenarios/mine_village_v2.yaml)",
    )
    parser.add_argument(
        "--profile",
        type=str,
        default=None,
        help="Experiment profile name from data/experiment_profiles/<name>.json",
    )
    parser.add_argument(
        "--experiment-config",
        type=Path,
        default=None,
        help="Path to an experiment config JSON file",
    )
    parser.add_argument(
        "--max-world-ticks",
        type=int,
        default=None,
        help=("Stop when world_tick reaches this value (default 30, or experiment config max_world_ticks)"),
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output directory (defaults to var/runs/<scenario>-<timestamp>)",
    )
    parser.add_argument(
        "--resume-from",
        type=Path,
        default=None,
        help="止めた run の OUT。その world.sqlite と beings.sqlite を --out に写し、続きから回す。",
    )
    args = parser.parse_args(argv)

    try:
        config_source, config_source_path = _load_experiment_config_source(
            profile=args.profile,
            config_path=args.experiment_config,
        )
        runtime_config_source = _runtime_config_mapping_from_source(config_source)
        _reject_removed_config_fields(config_source)
    except (OSError, ValueError) as e:
        parser.error(str(e))

    if config_source.get("world") in (None, "world_graph"):
        parser.error(
            'world が game_world ではありません。"world" の無い設定は古い世界のもので、古い世界はもう回せません。'
            'data/experiment_profiles/ の profile を --profile で渡すか、設定に "world": "game_world" を書いてください'
        )
    if config_source["world"] != GAME_WORLD:
        parser.error(f"unknown world {config_source['world']!r}. Use 'game_world'")

    scenario_arg = args.scenario
    if scenario_arg is None:
        raw_scenario = config_source.get("scenario")
        if raw_scenario:
            scenario_arg = Path(str(raw_scenario))
    if scenario_arg is None:
        parser.error("scenario is required. Pass --scenario or set 'scenario' in the experiment config.")
    args.scenario = scenario_arg

    if not args.scenario.exists():
        parser.error(f"scenario not found: {args.scenario}")

    if args.max_world_ticks is None:
        if config_source.get("max_world_ticks") is not None:
            args.max_world_ticks = int(config_source["max_world_ticks"])
        else:
            args.max_world_ticks = int("30")

    out_dir = args.out
    if out_dir is None:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out_dir = _REPO_ROOT / "var" / "runs" / f"{args.scenario.stem}-{ts}"

    return run_game_world(
        parser=parser,
        args=args,
        argv=list(sys.argv if argv is None else [sys.argv[0], *argv]),
        out_dir=out_dir,
        config_source=config_source,
        config_source_path=config_source_path,
        runtime_config_source=runtime_config_source,
    )


if __name__ == "__main__":
    raise SystemExit(main())
