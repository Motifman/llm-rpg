from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_rpg_world.experiment.infrastructure.recorded_run import NotAGameWorldRun, read_recorded_run
from tests.support.recorded_run_files import CHOOSING, WRITING, record_run, result


class TestReadRecordedRun:
    """read_recorded_run が、新しい世界の run の OUT を読み、行動を選んだ呼び出しと結果を結び、欠けた所を隠さないことを保証する。"""

    def test_choosing_calls_are_joined_with_their_results(self, tmp_path: Path) -> None:
        """行動を選んだ呼び出しは結果の行と結ばれ、書き起こしの呼び出しは行動を選んだ呼び出しに数えず、結果も無い。"""
        out = record_run(tmp_path / "r", {"a": CHOOSING, "w": WRITING}, {"a": result("REFUSED", "PRECONDITION")})

        run = read_recorded_run(out)

        [choosing] = run.choosing_calls
        writing = run.calls[1]
        joined = run.result_row_of(choosing)
        assert (choosing["llm_call_id"], writing["llm_call_id"]) == ("a", "w")
        assert joined is not None and joined["result"]["reason_code"] == "PRECONDITION"
        assert run.result_row_of(writing) is None
        assert run.ending is not None and run.ending["outcome"] == "ROUND_LIMIT_REACHED"

    def test_line_separators_inside_a_text_do_not_split_a_row(self, tmp_path: Path) -> None:
        """本文に U+2028 や U+0085 が入った行も、1 行として読める。"""
        system = "あなたは\u2028エイダ\u0085です。"
        out = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()}, system=system)

        run = read_recorded_run(out)

        assert [row["content"] for row in run.system_prompts] == [system]
        assert run.unreadable_lines == ()

    def test_broken_line_is_named_and_the_rest_is_read(self, tmp_path: Path) -> None:
        """途中で切れた行は、ファイルと行番号で名前が残り、ほかの行は読める。"""
        out = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()})
        calls = out / "prompt_dataset" / "calls.jsonl"
        with calls.open("a", encoding="utf-8") as lines:
            lines.write('{"llm_call_id": "b", ')

        run = read_recorded_run(out)

        assert len(run.calls) == 1
        assert run.unreadable_lines == (f"{calls}:2",)

    def test_run_from_before_the_results_were_recorded_has_none(self, tmp_path: Path) -> None:
        """turn_results.jsonl が無い run は、結果が 0 件ではなく、記録が無いと分かる。"""
        run = read_recorded_run(record_run(tmp_path / "r", {"a": CHOOSING}, {}))

        assert run.choice_results is None

    def test_run_of_the_old_world_is_refused(self, tmp_path: Path) -> None:
        """古い世界の run は読まずに断り、読むための道具があるタグを文に書く。"""
        out = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()}, world="world_graph")

        with pytest.raises(NotAGameWorldRun, match="before-old-world-removal"):
            read_recorded_run(out)

    @pytest.mark.parametrize("written", [None, json.dumps({"run_id": "r"}), "{"])
    def test_directory_without_the_mark_of_the_game_world_is_refused(self, written: str | None, tmp_path: Path) -> None:
        """run.json が無い、世界の印が無い、または壊れたディレクトリは、読まずに断る。"""
        (tmp_path / "prompt_dataset").mkdir()
        if written is not None:
            (tmp_path / "prompt_dataset" / "run.json").write_text(written)

        with pytest.raises(NotAGameWorldRun):
            read_recorded_run(tmp_path)
