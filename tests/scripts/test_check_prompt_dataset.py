"""scripts/check_prompt_dataset.py が、新しい世界の run の記録の抜けと食い違いを見つけることを保証する。"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from scripts.check_prompt_dataset import check_prompt_dataset
from scripts.run_scenario_experiment import main as run_experiment

from tests.support.recorded_run_files import CHOOSING, WRITING, record_run, result, rewrite_rows, told


def _errors(*run_dirs: Path, split_map: Path | None = None) -> list[str]:
    checked = check_prompt_dataset(run_dirs=run_dirs, split_map_path=split_map)
    assert checked.ok is (checked.errors == [])
    return checked.errors


class TestCheckPromptDataset:
    """check_prompt_dataset が、揃った run を通し、欠けた run では欠けた所を挙げることを保証する。"""

    def test_run_played_through_the_entrance_passes(self, tmp_path: Path) -> None:
        """入口から回した新しい世界のスタブの run は、そのまま検査に通り、4 人の 1 巡りの呼び出しと結果が 4 件ずつ数えられる。"""
        out = tmp_path / "run"
        run_experiment(["--profile", "smoke_stub_game_world", "--out", str(out), "--max-world-ticks", "1"])

        checked = check_prompt_dataset(run_dirs=[out])

        assert checked.errors == []
        assert checked.summary == {"runs_count": 1, "calls_count": 4, "choice_results_count": 4}

    def test_memory_writing_call_needs_no_result(self, tmp_path: Path) -> None:
        """書き起こしの呼び出しに結果の行が無くても、抜けとみなさない。"""
        assert _errors(record_run(tmp_path / "r", {"a": CHOOSING, "w": WRITING}, {"a": result()})) == []

    def test_choice_that_failed_before_being_sent_needs_no_call(self, tmp_path: Path) -> None:
        """接続先に送る前に落ちた選択は、CALL_FAILED の結果だけがあって呼び出しの行が無くても、食い違いとみなさない。"""
        out = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result(), "b": result("CALL_FAILED")})

        assert _errors(out) == []

    @pytest.mark.parametrize(
        ("results", "error"),
        [
            ({"b": result()}, "missing turn_result for llm_call_id 'a'"),
            ({"a": result(), "b": result()}, "orphan turn_result for llm_call_id 'b'"),
            ({"a": result(), "w": result()}, "orphan turn_result for llm_call_id 'w'"),
            ({}, "turn_results.jsonl is missing"),
        ],
    )
    def test_choice_and_result_that_do_not_match_are_named(
        self, results: dict[str, Any], error: str, tmp_path: Path
    ) -> None:
        """選んだ呼び出しに結果が無い、呼び出しの無い結果がある、書き起こしに結果がある、結果のファイルが無い、のどれも名前を挙げて落ちる。"""
        out = record_run(tmp_path / "r", {"a": CHOOSING, "w": WRITING}, results)

        assert any(error in found for found in _errors(out))

    @pytest.mark.parametrize(
        ("ending", "error"),
        [
            ({"outcome": "ERROR"}, "the run stopped on an error"),
            ({"llm_calls_not_recorded": 2}, "llm_calls_not_recorded is 2"),
            ({"choice_results_not_recorded": 3}, "choice_results_not_recorded is 3"),
            ({"llm_calls_recorded": 5}, "run_end says llm_calls_recorded is 5 but calls.jsonl has 1"),
            ({"llm_calls_recorded": None}, "run_end says llm_calls_recorded is None but calls.jsonl has 1"),
            ({"choice_results_recorded": 4}, "run_end says choice_results_recorded is 4 but turn_results.jsonl has 1"),
            ({"observations_not_recorded": 2}, "observations_not_recorded is 2"),
            ({"aux_llm_calls_not_recorded": 2}, "aux_llm_calls_not_recorded is 2"),
            ({"observations_recorded": 4}, "run_end says observations_recorded is 4 but observations.jsonl has 1"),
        ],
    )
    def test_run_that_ended_with_a_lack_fails(self, ending: dict[str, Any], error: str, tmp_path: Path) -> None:
        """例外で止まった run、書けなかった行のある run、run_end の数と呼び出し、結果、観測の行の数が違う run は落ちる。"""
        observations = [told(0, {"a": "鐘が鳴った。"})]
        out = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()}, ending=ending, observations=observations)

        assert _errors(out) == [f"{out}: {error}"]

    def test_only_a_run_that_counted_observations_must_have_them(self, tmp_path: Path) -> None:
        """観測を書いたと数えた run に observations.jsonl が無ければ落ち、この記録が入る前の run は落ちない。"""
        lost = record_run(tmp_path / "lost", {"a": CHOOSING}, {"a": result()}, ending={"observations_recorded": 1})
        old = record_run(tmp_path / "old", {"a": CHOOSING}, {"a": result()})

        assert _errors(lost, old) == [f"{lost}: observations.jsonl is missing"]

    @pytest.mark.parametrize(
        ("changed", "error"),
        [
            ({"player_id": 2}, "has player_id 2, but its call has 1"),
            ({"world_tick": 7}, "has world_tick 7, but its call has 0"),
            ({"run_id": "other"}, "has run_id 'other', but its call has 'r'"),
            ({"result": result("WON")}, "unknown outcome 'WON' for llm_call_id 'a'"),
        ],
    )
    def test_result_that_contradicts_its_call_is_named(
        self, changed: dict[str, Any], error: str, tmp_path: Path
    ) -> None:
        """結果の行の人、tick、run_id が呼び出しと違う run と、知らない outcome のある run は落ちる。"""
        out = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()})
        results = out / "prompt_dataset" / "turn_results.jsonl"
        rewrite_rows(results, [{**json.loads(results.read_text(encoding="utf-8")), **changed}])

        assert [error in found for found in _errors(out)] == [True]

    def test_run_without_its_conditions_fails(self, tmp_path: Path) -> None:
        """設定の記録 (experiment.config.resolved.json) が無い run は落ちる。"""
        out = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()}, conditions=None)

        assert _errors(out) == [f"{out}: experiment.config.resolved.json is missing or unreadable"]

    @pytest.mark.parametrize("name", ["calls", "system_prompts", "toolsets"])
    def test_missing_file_is_named(self, name: str, tmp_path: Path) -> None:
        """呼び出し、system prompt、ツールの記録がファイルごと無い run は、ファイルの名前を挙げて落ちる。"""
        out = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()})
        (out / "prompt_dataset" / f"{name}.jsonl").unlink()

        assert f"{out}: {name}.jsonl is missing" in _errors(out)

    def test_run_without_an_ending_fails(self, tmp_path: Path) -> None:
        """run_end の無い、書きかけの run は落ちる。"""
        out = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()})
        rewrite_rows(out / "trace.jsonl", [{"kind": "run_start", "payload": {}}])

        assert ["run_end is missing" in error for error in _errors(out)] == [True]

    def test_missing_system_prompt_and_toolset_are_named(self, tmp_path: Path) -> None:
        """呼び出しが指す system prompt とツールの本文が無い run は、両方を挙げて落ちる。"""
        out = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()})
        for name in ("system_prompts.jsonl", "toolsets.jsonl"):
            rewrite_rows(out / "prompt_dataset" / name, [])

        errors = _errors(out)

        assert len(errors) == 2
        assert "missing system_prompt" in errors[0] and "missing toolset" in errors[1]

    @pytest.mark.parametrize(
        ("break_it", "error"),
        [
            (lambda rows: [*rows, *rows], "duplicate calls.llm_call_id: 'a'"),
            (lambda rows: [*rows, []], "calls.jsonl:2"),
            (lambda rows: [{k: v for k, v in rows[0].items() if k != "metrics"}], "calls.jsonl:1 (no metrics)"),
            (lambda rows: [{**rows[0], "prompt": {}}], "calls.jsonl:1 (no prompt.messages, prompt.system_prompt_id"),
        ],
    )
    def test_repeated_and_unreadable_lines_are_named(
        self, break_it: Callable[[list[Any]], list[Any]], error: str, tmp_path: Path
    ) -> None:
        """同じ呼び出しが 2 行ある run と、読めない行や欄の欠けた行のある run は、行と欄の名前を挙げて落ちる。"""
        out = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()})
        calls = out / "prompt_dataset" / "calls.jsonl"
        rewrite_rows(calls, break_it([json.loads(calls.read_text(encoding="utf-8"))]))

        assert any(error in found for found in _errors(out))

    def test_capture_marked_incomplete_fails(self, tmp_path: Path) -> None:
        """記録が途中で欠けた印のある run は落ちる。"""
        out = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()})
        (out / "prompt_dataset" / "capture_status.json").write_text(
            json.dumps({"run_id": "r", "capture_incomplete": True})
        )

        assert _errors(out) == [f"{out}: capture_incomplete must be false"]

    def test_run_of_the_old_world_is_named_and_the_others_are_checked(self, tmp_path: Path) -> None:
        """古い世界の run は検査せずに挙げ、一緒に渡した新しい世界の run の検査は続ける。"""
        old = record_run(tmp_path / "old", {"a": CHOOSING}, {"a": result()}, world="world_graph")
        new = record_run(tmp_path / "new", {"a": CHOOSING}, {"b": result()})

        errors = _errors(old, new)

        assert str(old) in errors[0] and any("missing turn_result" in error for error in errors)

    def test_split_map_must_assign_each_run_once(self, tmp_path: Path) -> None:
        """split-map は run_id を run 単位で過不足なく 1 つの split にだけ割り当てる。"""
        run_a = record_run(tmp_path / "run-a", {"a": CHOOSING}, {"a": result()})
        run_b = record_run(tmp_path / "run-b", {"b": CHOOSING}, {"b": result()})
        split_map = tmp_path / "split.json"
        split_map.write_text(json.dumps({"train": ["run-a", "unknown"], "validation": ["run-a"]}))

        errors = _errors(run_a, run_b, split_map=split_map)

        assert errors == [
            "run_id 'run-a' appears in multiple splits",
            "split-map contains unknown run_id 'unknown'",
            "run_id 'run-b' is missing from split-map",
        ]
