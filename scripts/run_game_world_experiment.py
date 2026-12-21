"""新しい世界 (game_world) の run を 1 本回し、OUT に記録を残す。run_scenario_experiment.py から呼ばれる。"""

from __future__ import annotations

import argparse
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from scripts.experiment_run_records import format_duration, sha256_file, write_experiment_manifest

from ai_rpg_world.being.infrastructure.persistence.sqlite_being_store import StoredBeingsMismatchException
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.game_world_run import (
    BEINGS_SQLITE,
    GAME_WORLD,
    WORLD_SQLITE,
    aux_call_payload,
    prepare_game_world_play,
    run_summary,
)
from ai_rpg_world.experiment.infrastructure.llm.prompt_dataset_capture import PromptDatasetCaptureSink
from ai_rpg_world.experiment.infrastructure.llm_call_capture import CountedPromptSink
from ai_rpg_world.experiment.infrastructure.secret_masking import mask_secrets
from ai_rpg_world.experiment.infrastructure.trace_recorder import JsonlTraceRecorder
from ai_rpg_world.game_world.domain.exception.world_design_exception import WorldDesignFlawsException
from ai_rpg_world.game_world.infrastructure.world.stored_world_exception import StoredWorldMismatchException
from ai_rpg_world.play_session.infrastructure.persistence.sqlite_play_state_store import (
    StoredPlayStateMismatchException,
)

_RUN_START = "run_start"
_RUN_END = "run_end"
_AUX_LLM_CALL = "game_world.aux_llm_call"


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
    if args.snapshot_load_dir is not None or config_source.get("snapshot_save"):
        parser.error("the game world cannot save or load snapshots yet")
    # make experiment は OUT を渡すといつも保存先を付けるので、それだけでは断らない。保存しないことは表示と run_start に残す
    snapshot_save_skipped = args.snapshot_save_dir is not None
    if snapshot_save_skipped:
        print(
            f"[warn] the game world does not save snapshots yet; {args.snapshot_save_dir} is left unwritten", flush=True
        )
        args.snapshot_save_dir = None
    if args.publish_gist:
        parser.error("the game world cannot publish a gist yet")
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
        html_path=out_dir / "trace.html",
        config_source=config_source,
        config_source_path=config_source_path,
        runtime_config_source=runtime_config_source,
        resolved_config=settings,
        max_world_ticks=args.max_world_ticks,
        snapshot_save_dir=None,
        snapshot_load_dir=None,
        no_html=True,
        no_progress_jsonl=True,
        world=GAME_WORLD,
    )
    print(f"[run] world=game_world scenario={args.scenario.name} max_world_ticks={args.max_world_ticks}", flush=True)
    print(f"[out] {out_dir}", flush=True)
    # LLM に渡した入力と返ってきた出力は、古い世界と同じく prompt_dataset/ に全文で残す (#2321)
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
            snapshot_save_skipped=snapshot_save_skipped,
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
    # 選び続けて失敗して止まった run は、成果物は残すが比べる材料にならない
    return 1 if summary["outcome"] == "CHOOSING_KEPT_FAILING" else 0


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
        f"- choices resent without thinking after being cut off while thinking: {summary['choices_resent_without_thinking']} (still without a move: {summary['resent_choices_still_without_a_move']})",
        "- end state: world.sqlite, beings.sqlite (how to read them: docs/environment_model/design/persistence.md)",
        f"- elapsed: {format_duration(summary['elapsed_sec'])}",
        f"- discarded choices: {summary['discarded_choices']}",
        f"- memory writing failures: {failures if failures else 'none'}",
        _refused_handlers_line(summary["refused_handlers"]),
        _refused_actions_line(summary["refused_actions"]),
        _misfit_choices_line(summary["misfit_choices"]),
    ]
    if summary["stop_reasons"]:
        lines += ["", "## stop reasons", "", *(f"- {reason}" for reason in summary["stop_reasons"])]
    return "\n".join(lines) + "\n"
