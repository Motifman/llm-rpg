#!/usr/bin/env python3
"""シナリオの run を 1 本回し、OUT に記録を残す。

使い方::

    make experiment EXPERIMENT_PROFILE=<profile> OUT=var/runs/<run_id>
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
for p in (_REPO_ROOT, _REPO_ROOT / "src"):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

from scripts.experiment_run_records import (  # noqa: E402
    format_duration,
    sha256_file,
    write_experiment_manifest,
)

from ai_rpg_world.being.infrastructure.persistence.sqlite_being_store import StoredBeingsMismatchException  # noqa: E402
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings  # noqa: E402
from ai_rpg_world.experiment.infrastructure.game_world_run import (  # noqa: E402
    BEINGS_SQLITE,
    GAME_WORLD,
    WORLD_SQLITE,
    aux_call_payload,
    prepare_game_world_play,
    run_summary,
)
from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import PromptDatasetCaptureSink  # noqa: E402
from ai_rpg_world.experiment.infrastructure.llm_call_capture import CountedPromptSink  # noqa: E402
from ai_rpg_world.experiment.infrastructure.secret_masking import mask_secrets  # noqa: E402
from ai_rpg_world.experiment.infrastructure.trace_recorder import JsonlTraceRecorder  # noqa: E402
from ai_rpg_world.game_world.domain.exception.world_design_exception import WorldDesignFlawsException  # noqa: E402
from ai_rpg_world.game_world.infrastructure.world.stored_world_exception import (  # noqa: E402
    StoredWorldMismatchException,
)
from ai_rpg_world.play_session.infrastructure.persistence.sqlite_play_state_store import (  # noqa: E402
    StoredPlayStateMismatchException,
)

_EXPERIMENT_PROFILE_DIR = _REPO_ROOT / "data" / "experiment_profiles"

_RUN_START = "run_start"
_RUN_END = "run_end"
_AUX_LLM_CALL = "game_world.aux_llm_call"


def _load_dotenv_safe() -> None:
    """.env を best-effort で読み込む (失敗しても黙って続行)。"""
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv()
    except Exception:
        pass


def _json_config_value(value: Any) -> str:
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
    "snapshot_save": "新しい世界は snapshot を使いません。止めた run の続きは --resume-from で回します",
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
            args.max_world_ticks = 30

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


def run_game_world(
    *,
    parser: argparse.ArgumentParser,
    args: argparse.Namespace,
    argv: list[str],
    out_dir: Path,
    config_source: Mapping[str, Any],
    config_source_path: Path | None,
    runtime_config_source: Mapping[str, str],
) -> int:
    if args.max_world_ticks < 1:
        parser.error(f"max_world_ticks must be >= 1 for the game world, got {args.max_world_ticks}")
    # 終わりの世界と記憶は OUT のファイルに残す。前の run のものが残っていると、どちらの終わりか分からなくなる
    for left in (WORLD_SQLITE, BEINGS_SQLITE):
        if (out_dir / left).exists():
            parser.error(f"{out_dir / left} already exists. Use a new OUT for each game world run")
    resume_from: Path | None = args.resume_from
    if resume_from is not None:
        for kept in (WORLD_SQLITE, BEINGS_SQLITE):
            if not (resume_from / kept).is_file():
                parser.error(f"{resume_from / kept} does not exist. Pass the OUT of a stopped game world run")
    try:
        settings = GameWorldPlaySettings.from_runtime_config(runtime_config_source)
    except ValueError as error:
        parser.error(str(error))
    scenario_hash = sha256_file(args.scenario)
    try:
        play = _prepared_without_leaving_a_world(
            out_dir,
            lambda: prepare_game_world_play(
                scenario_path=args.scenario,
                scenario_hash=scenario_hash,
                settings=settings,
                round_limit=args.max_world_ticks,
                out_dir=out_dir,
                resume_from=resume_from,
            ),
        )
    except WorldDesignFlawsException as flaws:
        parser.error(f"{args.scenario} has design flaws: {flaws}")
    except (
        ValueError,
        StoredWorldMismatchException,
        StoredBeingsMismatchException,
        StoredPlayStateMismatchException,
    ) as error:
        parser.error(f"cannot prepare the game world: {error}")
    if resume_from is not None:
        # 乱数は前の run が止めたときの状態から続けるので、この run の SCENARIO_RANDOM_SEED は使わない
        print(
            f"[resume] from {resume_from}; random draws continue from it, so SCENARIO_RANDOM_SEED is not used",
            flush=True,
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    trace_path = out_dir / "trace.jsonl"
    report_path = out_dir / "report.md"
    manifest_path, manifest_sha256 = write_experiment_manifest(
        out_dir=out_dir,
        argv=argv,
        scenario_path=args.scenario,
        trace_path=trace_path,
        report_path=report_path,
        config_source=config_source,
        config_source_path=config_source_path,
        runtime_config_source=runtime_config_source,
        resolved_config=settings,
        max_world_ticks=args.max_world_ticks,
        world=GAME_WORLD,
    )
    print(f"[run] world=game_world scenario={args.scenario.name} max_world_ticks={args.max_world_ticks}", flush=True)
    print(f"[out] {out_dir}", flush=True)
    # LLM に渡した入力と返ってきた出力は、prompt_dataset/ に全文で残す (#2321)
    prompts = CountedPromptSink(
        PromptDatasetCaptureSink(
            run_dir=out_dir,
            run_id=out_dir.name,
            run_metadata={
                "world": GAME_WORLD,
                "experiment_manifest_path": str(manifest_path),
                "experiment_manifest_sha256": manifest_sha256,
                "profile": config_source.get("profile"),
                "scenario_path": str(args.scenario),
                "scenario_sha256": scenario_hash,
            },
            failure_policy="fail",
        )
    )
    started = time.monotonic()
    with JsonlTraceRecorder(trace_path) as rec:
        rec.record(
            _RUN_START,
            world=GAME_WORLD,
            scenario=args.scenario.name,
            scenario_sha256=scenario_hash,
            max_world_ticks=args.max_world_ticks,
            experiment_profile=config_source.get("profile"),
            experiment_manifest_path=str(manifest_path),
            experiment_manifest_sha256=manifest_sha256,
            **settings.to_trace_dict(),
        )
        try:
            # 書き起こしは裏のスレッドで呼ぶので、tick は入れない (世界の保存先に触れない)
            play.forward_aux_calls(lambda call: rec.record(_AUX_LLM_CALL, call=aux_call_payload(call)))
            summary = run_summary(play.play(prompts=prompts, run_id=out_dir.name))
        except BaseException as error:
            # 途中で落ちた run も、run_end が無いと終わったのか書きかけなのか見分けられない
            rec.record(_RUN_END, world=GAME_WORLD, outcome="ERROR", error=mask_secrets(repr(error)))
            raise
        summary["elapsed_sec"] = time.monotonic() - started
        summary["resumed_from"] = None if resume_from is None else str(resume_from)
        summary["world_sqlite"] = str(out_dir / WORLD_SQLITE)
        summary["beings_sqlite"] = str(out_dir / BEINGS_SQLITE)
        rec.record(_RUN_END, **summary)
    report_path.write_text(_game_world_report(args.scenario, summary), encoding="utf-8")
    (out_dir / args.scenario.name).write_bytes(args.scenario.read_bytes())
    print(f"[report] {report_path}", flush=True)
    print(f"[trace] {trace_path}", flush=True)
    print(f"[done] outcome={summary['outcome']} last_tick={summary['last_tick']}", flush=True)
    # 選び続けて失敗したか、支払いを理由に断られて止まった run は、成果物は残すが比べる材料にならない
    return 1 if summary["outcome"] in {"CHOOSING_KEPT_FAILING", "CHOOSING_REFUSED_FOR_PAYMENT"} else 0


def _prepared_without_leaving_a_world(out_dir: Path, prepare: Callable[[], Any]) -> Any:
    # 組み立ての途中で断ると、作りかけの保存先が残り、シナリオを直して同じ OUT でやり直すと断られる
    try:
        return prepare()
    except BaseException:
        (out_dir / WORLD_SQLITE).unlink(missing_ok=True)
        (out_dir / BEINGS_SQLITE).unlink(missing_ok=True)
        raise


def _refused_handlers_line(refused: Mapping[str, Any]) -> str:
    line = f"- handlers refused by the world: {refused['total']}"
    if not refused["counts"]:
        return line
    counts = ", ".join(f"{c['handler']} {c['error_code']}: {c['count']}" for c in refused["counts"])
    return f"{line} ({counts})"


def _refused_actions_line(refused: Mapping[str, Any]) -> str:
    line = f"- actions refused by the world: {refused['total']}"
    if not refused["counts"]:
        return line
    counts = ", ".join(f"{c['action']} {c['reason']}: {c['count']}" for c in refused["counts"])
    return f"{line} ({counts})"


def _misfit_choices_line(misfits: Mapping[str, Any]) -> str:
    line = f"- choices that fit no offered action: {misfits['total']}"
    if not misfits["counts"]:
        return line
    counts = ", ".join(f"{c['tool']}: {c['count']}" for c in misfits["counts"])
    return f"{line} ({counts})"


def _forgotten_line(forgotten: Sequence[Mapping[str, Any]]) -> str:
    lost = Counter(one["person"] for one in forgotten if not one["backstory_came_later"])
    line = f"- ranges of old experiences forgotten without a backstory: {lost.total()}"
    came_later = len(forgotten) - lost.total()
    notes = [f"{person}: {count}" for person, count in sorted(lost.items())]
    notes += [f"backstory came later: {came_later}"] if came_later else []
    return f"{line} ({', '.join(notes)})" if notes else line


def _game_world_report(scenario_path: Path, summary: Mapping[str, Any]) -> str:
    failures = summary["memory_writing_failures"]
    lines = [
        f"# {scenario_path.stem} run (game_world)",
        "",
        f"- outcome: {summary['outcome']}",
        f"- last_tick: {summary['last_tick']}",
        f"- finished turns: {summary['finished_turns']}",
        f"- LLM calls written to prompt_dataset: {summary['llm_calls_recorded']} (not written: {summary['llm_calls_not_recorded']})",
        f"- choice results written to prompt_dataset: {summary['choice_results_recorded']} (not written: {summary['choice_results_not_recorded']})",
        f"- observations written to prompt_dataset: {summary['observations_recorded']} (not written: {summary['observations_not_recorded']})",
        f"- costs of background LLM calls written to trace: {summary['aux_llm_calls_recorded']} (not written: {summary['aux_llm_calls_not_recorded']})",
        f"- choices resent without thinking after being cut off while thinking: {summary['choices_resent_without_thinking']} (still without a move: {summary['resent_choices_still_without_a_move']})",
        "- end state: world.sqlite, beings.sqlite (how to read them: docs/environment_model/design/persistence.md)",
        f"- elapsed: {format_duration(summary['elapsed_sec'])}",
        f"- discarded choices: {summary['discarded_choices']}",
        f"- memory writing failures: {failures if failures else 'none'}",
        _forgotten_line(summary["forgotten_without_backstory"]),
        _refused_handlers_line(summary["refused_handlers"]),
        _refused_actions_line(summary["refused_actions"]),
        _misfit_choices_line(summary["misfit_choices"]),
    ]
    if summary["stop_reasons"]:
        lines += ["", "## stop reasons", "", *(f"- {reason}" for reason in summary["stop_reasons"])]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
