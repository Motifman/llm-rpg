"""run の索引が、成果物が消えた後も条件を覚えていることを保証する。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from scripts.build_run_index import build_index, main, read_index, write_index
from scripts.run_scenario_experiment import main as run_experiment

from tests.support.recorded_run_files import CHOOSING, WRITING, record_run, result


def _run_dir(root: Path, name: str, *, config: dict[str, Any] | None = None, **recorded: Any) -> Path:
    recorded = {"calls": {"a": CHOOSING}, "results": {"a": result()}, **recorded}
    return record_run(root / name, conditions=config, **recorded)


def _config(**overrides: Any) -> dict[str, Any]:
    return {
        "profile": "some_profile",
        "scenario_path": "data/scenarios/some_scenario.yaml",
        "scenario_sha256": "a" * 64,
        "max_world_ticks": 80,
        "git": {"commit": "b" * 40, "dirty": False},
        "runtime_config": {"llm_values": {"LLM_MODEL": "some/model"}},
        **overrides,
    }


def _rows(runs_dir: Path) -> list[dict[str, Any]]:
    return list(build_index(runs_dir).rows)


class TestOneRowPerRun:
    """新しい世界の run 1 本が 1 行になり、後から引ける列を持つことを保証する。"""

    def test_run_played_through_the_entrance_becomes_one_row(self, tmp_path: Path) -> None:
        """入口から回したスタブの run は、commit、profile、シナリオ、終わり方、呼び出しと行動の数の入った 1 行になる。"""
        run_experiment(["--profile", "smoke_stub_game_world", "--out", str(tmp_path / "r1"), "--max-world-ticks", "1"])

        [row] = _rows(tmp_path)

        assert (row["id"], row["kind"], row["world"]) == ("r1", "run", "game_world")
        assert (row["profile"], row["scenario"]) == ("smoke_stub_game_world", "mine_village_v2.yaml")
        assert (row["max_world_ticks"], row["conditions_recoverable"]) == (1, True)
        assert row["git_commit"] is not None and row["scenario_sha256"] is not None
        metrics = row["metrics"]
        assert (metrics["outcome"], metrics["last_tick"], metrics["llm_calls"]) == ("ROUND_LIMIT_REACHED", 1, 4)
        assert (metrics["action_results"], metrics["action_failures"]) == (4, 0)

    def test_model_and_the_run_it_continues_are_kept(self, tmp_path: Path) -> None:
        """使ったモデルと、続きから回した run なら前の run の名前が入る。"""
        _run_dir(tmp_path, "r1", config=_config(), ending={"resumed_from": "/somewhere/var/runs/r0"})

        [row] = _rows(tmp_path)

        assert (row["model"], row["resumed_from"]) == ("some/model", "r0")

    def test_choices_are_counted_by_what_became_of_them(self, tmp_path: Path) -> None:
        """選んだ行動を結果ごとに数え、世界が断った手だけを理由ごとの失敗に入れ、選び間違いは世界で試みた数に入れない。"""
        results = {
            "a": result(),
            "b": result("REFUSED", "PRECONDITION"),
            "c": result("REFUSED", "PRECONDITION"),
            "d": result("REFUSED", "BUSY"),
            "e": result("MISFIT"),
            "f": result("CALL_FAILED", "Timeout"),
        }
        _run_dir(tmp_path, "r1", calls=dict.fromkeys(results, CHOOSING), results=results)

        [row] = _rows(tmp_path)

        metrics = row["metrics"]
        assert metrics["choices_by_outcome"] == {"DONE": 1, "REFUSED": 3, "MISFIT": 1, "CALL_FAILED": 1}
        assert (metrics["action_results"], metrics["action_failures"]) == (4, 3)
        assert metrics["failures_by_code"] == {"PRECONDITION": 2, "BUSY": 1}

    def test_cost_covers_the_memory_writing_calls(self, tmp_path: Path) -> None:
        """費用は書き起こしの呼び出しも足し、費用の分からない呼び出しは数で残す。"""
        _run_dir(
            tmp_path,
            "r1",
            calls={"a": CHOOSING, "w": WRITING, "x": WRITING},
            metrics={"a": {"cost_usd": 0.01}, "w": {"cost_usd": 0.002}},
        )

        [row] = _rows(tmp_path)

        assert (row["metrics"]["cost_usd"], row["metrics"]["calls_without_cost"]) == (0.012, 1)
        assert row["metrics"]["llm_calls_by_phase"] == {CHOOSING: 1, WRITING: 2}

    def test_run_from_before_the_results_were_recorded_has_no_action_counts(self, tmp_path: Path) -> None:
        """結果の記録が無い run も行になるが、行動の数は 0 と書かず、欄を置かない。"""
        _run_dir(tmp_path, "r1", results={})

        [row] = _rows(tmp_path)

        assert row["metrics"]["llm_calls"] == 1
        assert row["metrics"]["choices_without_result"] == 1
        assert "action_results" not in row["metrics"]

    def test_what_the_record_lacks_is_kept_beside_the_counts(self, tmp_path: Path) -> None:
        """結果の無い選択の数と、run_end が数えた書けなかった行の数が残り、少ない数を全部の数と読み違えない。"""
        _run_dir(
            tmp_path,
            "r1",
            calls={"a": CHOOSING, "b": CHOOSING, "w": WRITING},
            ending={"llm_calls_not_recorded": 2, "choice_results_not_recorded": 1},
        )

        [row] = _rows(tmp_path)

        metrics = row["metrics"]
        assert (metrics["action_results"], metrics["choices_without_result"]) == (1, 1)
        assert (metrics["llm_calls_not_recorded"], metrics["choice_results_not_recorded"]) == (2, 1)

    def test_run_without_the_calls_file_has_no_call_counts(self, tmp_path: Path) -> None:
        """呼び出しの記録がファイルごと無い run も行になるが、呼び出しと費用は 0 と書かず、欄を置かない。"""
        (_run_dir(tmp_path, "r1") / "prompt_dataset" / "calls.jsonl").unlink()

        [row] = _rows(tmp_path)

        assert row["metrics"]["action_results"] == 1
        assert not {"llm_calls", "llm_calls_by_phase", "cost_usd", "calls_without_cost"} & set(row["metrics"])

    def test_broken_run_does_not_stop_the_others(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """設定の記録の形が違って行を作れない run があっても、ほかの run の行は書き、作れなかった run の名前を出して失敗で終わる。"""
        runs = tmp_path / "runs"
        _run_dir(runs, "broken", config={"git": "commit ではない文字"})
        _run_dir(runs, "fine")
        index = tmp_path / "run_index.jsonl"

        assert main(["--runs-dir", str(runs), "--index", str(index)]) == 1

        assert [row["id"] for row in read_index(index)] == ["fine"]
        assert "行を作れなかった: broken" in capsys.readouterr().err

    def test_a_run_without_a_config_is_still_listed(self, tmp_path: Path) -> None:
        """条件の記録が無い run も行にし、条件を復元できないと印を付ける。"""
        _run_dir(tmp_path, "manual")
        _run_dir(tmp_path, "with_config", config=_config())

        assert [(row["id"], row["conditions_recoverable"]) for row in _rows(tmp_path)] == [
            ("manual", False),
            ("with_config", True),
        ]

    def test_old_world_runs_are_named_instead_of_read(self, tmp_path: Path) -> None:
        """古い世界の run は行にせず、読まなかった名前を返す。trace が無いディレクトリは run とみなさない。"""
        _run_dir(tmp_path, "old", world="world_graph")
        (tmp_path / "not_a_run").mkdir()

        built = build_index(tmp_path)

        assert (built.rows, built.not_game_world) == ([], ["old"])

    def test_a_broken_line_does_not_stop_the_scan(self, tmp_path: Path) -> None:
        """壊れた行があっても、その run を落とさず、読めた分と読めなかった行の数を残す。"""
        run = _run_dir(tmp_path, "r1")
        with (run / "trace.jsonl").open("a") as handle:
            handle.write("{壊れた行\n")

        [row] = _rows(tmp_path)

        assert (row["metrics"]["llm_calls"], row["metrics"]["unreadable_lines"]) == (1, 1)


class TestTheIndexOutlivesTheArtifacts:
    """手元に無い run の行を、作り直しで失わないことを保証する。"""

    def test_rebuilding_keeps_the_rows_it_cannot_read(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """道具を回し直すと、成果物の無い run と古い世界の run の行はそのまま残り、読めた run の行だけが入れ替わる。"""
        index = tmp_path / "run_index.jsonl"
        gone = {"kind": "run", "id": "gone", "git_commit": "c" * 40}
        old = {"kind": "run", "id": "old", "metrics": {"action_results": 639}}
        write_index(index, [gone, old, {"kind": "run", "id": "here", "git_commit": "stale"}])
        runs = tmp_path / "runs"
        _run_dir(runs, "here", config=_config())
        _run_dir(runs, "old", world="world_graph")

        main(["--runs-dir", str(runs), "--index", str(index)])

        kept = {row["id"]: row for row in read_index(index)}
        assert (kept["gone"], kept["old"], kept["here"]["git_commit"]) == (gone, old, "b" * 40)
        assert "読まなかった: 1 件 (old)" in capsys.readouterr().out

    @pytest.mark.parametrize("line", ['{"kind": "run", ', '["run"]', '{"kind": "run"}'])
    def test_unreadable_line_in_the_index_stops_the_rebuilding(self, line: str, tmp_path: Path) -> None:
        """索引に壊れた行や id の無い行があると、場所を挙げて止まり、索引は 1 文字も書き換えない。"""
        index = tmp_path / "run_index.jsonl"
        index.write_text(f'{{"id": "gone"}}\n{line}\n', encoding="utf-8")
        before = index.read_bytes()
        _run_dir(tmp_path / "runs", "r1")

        with pytest.raises(ValueError, match="run_index.jsonl:2"):
            main(["--runs-dir", str(tmp_path / "runs"), "--index", str(index)])

        assert index.read_bytes() == before

    def test_rows_are_written_one_per_line(self, tmp_path: Path) -> None:
        """1 行 1 件で書く。grep と jq で引けることが索引の目的なので。"""
        index = tmp_path / "run_index.jsonl"
        write_index(index, [{"kind": "run", "id": "a"}, {"kind": "run", "id": "b"}])

        lines = index.read_text().strip().splitlines()

        assert len(lines) == 2
        assert [json.loads(line)["id"] for line in lines] == ["a", "b"]

    def test_rows_are_ordered_by_id(self, tmp_path: Path) -> None:
        """並びを id で固定する。作り直すたびに差分が出ると commit が読めない。"""
        index = tmp_path / "run_index.jsonl"
        write_index(index, [{"kind": "run", "id": "b"}, {"kind": "run", "id": "a"}])

        assert [r["id"] for r in read_index(index)] == ["a", "b"]

    def test_a_row_without_an_id_is_rejected(self, tmp_path: Path) -> None:
        """id の無い行は書かない。置き換えの基準が無いと重複する。"""
        with pytest.raises(ValueError):
            write_index(tmp_path / "run_index.jsonl", [{"kind": "run"}])


class TestProbesUseTheSameShape:
    """probe の結果が、run と同じ形で同じ索引に載ることを保証する。"""

    def test_a_probe_row_keeps_the_common_keys(self, tmp_path: Path) -> None:
        """kind が違うだけで、引くための列は run と同じにする。"""
        index = tmp_path / "run_index.jsonl"
        row = {
            "kind": "probe",
            "id": "jev_action_name_rescue_20260920",
            "measured_at": "2026-09-20T05:15:47+00:00",
            "git_commit": "d" * 40,
            "conditions_recoverable": True,
            "metrics": {"rescued": 71, "real_total": 99},
        }

        written = write_index(index, [row], merge=True)

        assert written[0]["kind"] == "probe"
        assert set(("kind", "id", "measured_at", "git_commit")) <= set(written[0])


class TestTheProbeRowMatchesTheRunShape:
    """probe の行が、run の行と同じ列で引けることを保証する。"""

    def test_the_probe_row_carries_the_same_columns(self, tmp_path: Path) -> None:
        """kind 以外の引くための列が run と揃う。

        揃えないと、同じ索引に載せても横断で引けない。
        """
        from scripts.jev_action_name_rescue_demo import index_row

        payload = {
            "conditions": {
                "measured_at": "2026-09-20T05:15:47+00:00",
                "git_commit": "e" * 40,
                "git_dirty": False,
                "cases_sha256": "f" * 64,
            },
            "model": "typesafe/jev-1.13",
            "variant": "full",
            "min_confidence": 0.7,
            "label_lookup": {"exact": 132},
        }
        summary = {
            "real_total": 99,
            "control_total": 99,
            "methods": {
                "jev": {"rescued": 71, "false_rescue": 10},
                "difflib": {"rescued": 14},
                "normalized": {"rescued": 2},
            },
            "control_labelled": {"wrong": 1},
        }

        row = index_row(payload, summary, tmp_path / "report.html")

        assert row["kind"] == "probe"
        assert row["conditions_recoverable"] is True
        assert row["metrics"]["rescued"] == 71
        assert row["metrics"]["false_rescue_labelled_wrong"] == 1
        for column in (
            "id",
            "measured_at",
            "git_commit",
            "git_dirty",
            "profile",
            "scenario",
            "model",
            "metrics",
            "artifacts",
        ):
            assert column in row, column

    def test_a_result_without_conditions_gets_no_recoverable_mark(self, tmp_path: Path) -> None:
        """条件の無い結果は、復元できないと印が付く (**正の対照**)。"""
        from scripts.jev_action_name_rescue_demo import index_row

        row = index_row(
            {"conditions": {}, "model": "m"},
            {
                "real_total": 1,
                "control_total": 0,
                "methods": {
                    "jev": {"rescued": 0, "false_rescue": 0},
                    "difflib": {"rescued": 0},
                    "normalized": {"rescued": 0},
                },
            },
            tmp_path / "report.html",
        )

        assert row["conditions_recoverable"] is False
