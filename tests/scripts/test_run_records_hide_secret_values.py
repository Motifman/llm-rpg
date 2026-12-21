"""run の OUT に残る記録に、秘密の値が残らないことを保証する。値はすべて作り物。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from scripts.experiment_run_records import mask_secret_values, write_experiment_manifest
from scripts.run_scenario_experiment import main

from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay

_REPO_ROOT = Path(__file__).resolve().parents[2]
_FAKE = "FAKEVALUE0123456789"


def _everything_written(out: Path) -> str:
    return "\n".join(path.read_bytes().decode("utf-8", errors="ignore") for path in out.rglob("*") if path.is_file())


class TestSecretsInTheSettings:
    """profile と起動引数に紛れた秘密の値が、run の設定の記録に残らないことを保証する。"""

    def test_values_are_masked_at_any_depth(self) -> None:
        """名前に API_KEY、token、authorization を含む欄は値ごと *** になり、ほかの欄は文の中の値だけが伏せられ、普通の文はそのまま残る。"""
        masked = mask_secret_values(
            {
                "runtime_config": {"OPENAI_API_KEY": "sk-secret"},
                "nested": [{"token": "tok-secret"}, {"plain": "visible"}],
                "headers": {"Authorization": "Bearer hidden-value"},
                "note": f"api_key={_FAKE}",
            }
        )

        assert masked == {
            "runtime_config": {"OPENAI_API_KEY": "***"},
            "nested": [{"token": "***"}, {"plain": "visible"}],
            "headers": {"Authorization": "***"},
            "note": "api_key=<masked>",
        }

    def test_launch_arguments_are_masked_in_the_manifest(self, tmp_path: Path) -> None:
        """起動引数に書かれた値は、experiment.config.resolved.json の argv で伏せられ、ほかの引数はそのまま残る。"""
        scenario = tmp_path / "s.yaml"
        scenario.write_text("x", encoding="utf-8")

        manifest, _ = write_experiment_manifest(
            out_dir=tmp_path,
            argv=["run.py", "--note", f"api_key={_FAKE}"],
            scenario_path=scenario,
            trace_path=tmp_path / "trace.jsonl",
            report_path=tmp_path / "report.md",
            html_path=tmp_path / "trace.html",
            config_source={},
            config_source_path=None,
            runtime_config_source={},
            resolved_config=SimpleNamespace(to_trace_dict=dict),
            max_world_ticks=1,
            snapshot_save_dir=None,
            snapshot_load_dir=None,
            no_html=True,
            no_progress_jsonl=True,
        )

        assert json.loads(manifest.read_text())["argv"] == ["run.py", "--note", "api_key=<masked>"]

    def test_endpoint_with_a_password_stops_the_run_before_anything_is_written(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """接続先の URL に利用者名と合言葉を書いた設定で回すと、run を始めずに止まり、断る文にも OUT にも値が無い。"""
        profile = json.loads(
            (_REPO_ROOT / "data/experiment_profiles/game_world_mine_v2_v41_thinking_capped.json").read_text()
        )
        profile["runtime_config"]["OPENAI_API_BASE"] = f"https://someone:{_FAKE}@example.invalid/v1"
        config = tmp_path / "experiment.json"
        config.write_text(json.dumps(profile), encoding="utf-8")
        out = tmp_path / "run"

        with patch("litellm.completion", side_effect=AssertionError("called")), pytest.raises(SystemExit) as stopped:
            main(["--experiment-config", str(config), "--out", str(out), "--max-world-ticks", "1"])

        shown = capsys.readouterr()
        assert stopped.value.code == 2
        assert "OPENAI_API_BASE must not contain a user name" in shown.err
        assert _FAKE not in shown.err + shown.out
        assert _FAKE not in _everything_written(out)


class TestSecretsInTheErrorOfAStoppedRun:
    """落ちた run の記録に、例外の文に入っていた秘密の値が残らないことを保証する。"""

    def test_run_end_masks_the_error(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """遊びの途中の例外の文に値が入っていると、run_end の error には伏せた文が残り、OUT のどのファイルにも値が無い。"""

        def broken(*_: object, **__: object) -> None:
            raise RuntimeError(f"store broke: api_key={_FAKE}")

        monkeypatch.setattr(GameWorldPlay, "play", broken)
        out = tmp_path / "run"

        with pytest.raises(RuntimeError, match="store broke"):
            main(["--profile", "smoke_stub_game_world", "--out", str(out)])

        rows = [json.loads(line) for line in (out / "trace.jsonl").read_text().splitlines()]
        [end] = [row["payload"] for row in rows if row["kind"] == "run_end"]
        assert end["outcome"] == "ERROR"
        assert end["error"] == "RuntimeError('store broke: api_key=<masked>')"
        assert _FAKE not in _everything_written(out)
