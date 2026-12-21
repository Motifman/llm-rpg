"""run の OUT に残す記録を書く、どちらの世界の run でも使う部品。"""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ai_rpg_world.experiment.infrastructure.secret_masking import mask_secrets

_REPO_ROOT = Path(__file__).resolve().parents[1]


def format_duration(seconds: float) -> str:
    """秒を MM:SS / HH:MM:SS 表記に整形する。"""
    seconds = max(0, int(seconds))
    if seconds < 3600:
        return f"{seconds // 60:02d}:{seconds % 60:02d}"
    return f"{seconds // 3600}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"


_SECRET_KEY_FRAGMENTS = ("API_KEY", "AUTHORIZATION", "TOKEN", "SECRET", "PASSWORD")


def mask_secret_values(value: Any, *, key_name: str = "") -> Any:
    """manifest に秘密値が残らないよう再帰的に伏せる。"""
    normalized_key = key_name.upper()
    if any(fragment in normalized_key for fragment in _SECRET_KEY_FRAGMENTS):
        return "***"
    if isinstance(value, dict):
        return {k: mask_secret_values(v, key_name=str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_secret_values(v) for v in value]
    if isinstance(value, str):
        return mask_secrets(value)
    return value


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _run_git(args: list[str]) -> str | None:
    try:
        out = subprocess.check_output(
            ["git", *args],
            cwd=_REPO_ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
        )
    except Exception:
        return None
    return out.strip()


def _git_metadata() -> dict[str, Any]:
    status = _run_git(["status", "--porcelain"])
    dirty_files: list[str] = []
    if status:
        dirty_files = [line[3:] for line in status.splitlines() if len(line) > 3]
    diff = _run_git(["diff", "--binary"])
    staged_diff = _run_git(["diff", "--cached", "--binary"])
    combined_diff = (diff or "") + (staged_diff or "")
    return {
        "commit": _run_git(["rev-parse", "HEAD"]),
        "branch": _run_git(["branch", "--show-current"]),
        "dirty": bool(status),
        "dirty_files": dirty_files,
        "dirty_diff_sha256": (hashlib.sha256(combined_diff.encode("utf-8")).hexdigest() if combined_diff else None),
    }


def write_experiment_manifest(
    *,
    out_dir: Path,
    argv: list[str],
    scenario_path: Path,
    trace_path: Path,
    report_path: Path,
    html_path: Path,
    config_source: Mapping[str, Any],
    config_source_path: Path | None,
    runtime_config_source: Mapping[str, str],
    resolved_config: Any,
    max_world_ticks: int,
    snapshot_save_dir: Path | None,
    snapshot_load_dir: Path | None,
    no_html: bool,
    no_progress_jsonl: bool,
    world: str = "world_graph",
) -> tuple[Path, str]:
    source_payload = mask_secret_values(dict(config_source))
    source_path = out_dir / "experiment.config.source.json"
    source_path.write_text(
        json.dumps(source_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    resolved_payload = {
        "schema_version": 1,
        "world": world,
        "profile": config_source.get("profile"),
        "config_source_path": str(config_source_path) if config_source_path else None,
        "argv": mask_secret_values(list(argv)),
        "cwd": str(Path.cwd()),
        "out_dir": str(out_dir),
        "scenario_path": str(scenario_path),
        "scenario_sha256": sha256_file(scenario_path),
        "trace_path": str(trace_path),
        "report_path": str(report_path),
        "html_path": None if no_html else str(html_path),
        "progress_jsonl_path": None if no_progress_jsonl else str(out_dir / "progress.jsonl"),
        "max_world_ticks": int(max_world_ticks),
        "snapshot_save_dir": str(snapshot_save_dir) if snapshot_save_dir else None,
        "snapshot_load_dir": str(snapshot_load_dir) if snapshot_load_dir else None,
        "runtime_config_source": mask_secret_values(dict(sorted(runtime_config_source.items()))),
        "runtime_config": resolved_config.to_trace_dict(),
        "git": _git_metadata(),
    }
    resolved_path = out_dir / "experiment.config.resolved.json"
    resolved_path.write_text(
        json.dumps(resolved_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    digest = sha256_file(resolved_path)
    return resolved_path, digest
