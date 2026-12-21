"""scripts/build_run_analysis.py が、AI が run を通読する材料を書き出し、AI の書いた文を確かめてから画面に入れることを保証する。"""

from __future__ import annotations

import json
import re
from html import unescape
from pathlib import Path
from typing import Any

import pytest
from scripts.build_run_analysis import main

from tests.support.recorded_run_files import CHOOSING, WRITING, change_call, forgotten, record_run, result, told

_THOUGHT = "ここは静かにしておこう。"


def _prompt(*events: str) -> dict[str, Any]:
    lines = "\n".join(f"- [1 日目] {event}" for event in events)
    messages = [{"role": "user", "content": f"【直近の出来事】\n{lines}\n\n【メモ】\n(なし)"}]
    return {"messages": messages, "system_prompt_id": None, "toolset_id": None}


def _run(tmp_path: Path) -> Path:
    refused = {**result("REFUSED", "PRECONDITION"), "noticed": "扉は開かなかった。"}
    run = record_run(
        tmp_path / "r",
        {"a": CHOOSING, "b": CHOOSING, "w": WRITING},
        {"a": result(), "b": refused},
        observations=[told(0, dict.fromkeys("ab", "鐘が鳴った。"))],
    )
    arguments = {"content": "誰かいるか", "inner_thought": _THOUGHT, "memo": [{"do": "add", "text": "扉を調べる"}]}
    said = {"name": "speak", "arguments": arguments}
    change_call(run, "a", being_id="a", character_name="アン", prompt=_prompt("鐘が鳴った。"), output=said)
    change_call(run, "b", being_id="b", character_name="ベン", prompt=_prompt("鐘が鳴った。", "雨が降った。"))
    change_call(run, "w", being_id="a", character_name="アン", output={"episodes": [{"body": "鐘の音を覚えている。"}]})
    return run


class TestMaterialToRead:
    """--material が、run を最初から最後まで読める文を、引用に使う番号つきで書き出すことを保証する。"""

    def test_every_hand_and_writing_has_the_number_to_quote(self, tmp_path: Path) -> None:
        """手には番号、名前、道具、結果、心の声、発言、メモ、本人に出た文が、書き起こしには番号と本文が出る。画面は作らない。"""
        run = _run(tmp_path)

        assert main([str(run), "--material", str(tmp_path / "m.txt")]) == 0

        text = (tmp_path / "m.txt").read_text(encoding="utf-8")
        assert "[te1] アン speak" in text and "→ DONE" in text
        for words in (
            f"心の声: {_THOUGHT}",
            "発言: 誰かいるか",
            "メモ: add 扉を調べる",
            "本人に出た文: 扉は開かなかった。",
        ):
            assert words in text
        assert "[kaki1] 1 巡り目 アン episode_writing\n  鐘の音を覚えている。" in text
        assert "1 / 2 手 REFUSED PRECONDITION: 扉は開かなかった。\n  te2(ベン)" in text
        assert not (run / "analysis.html").exists()

    def test_event_known_to_several_people_is_written_once(self, tmp_path: Path) -> None:
        """2 人が知った出来事の文は、すべての手の欄に 1 度だけ出て、2 人目の手には番号だけが出る。1 人だけが知ったことは文で出る。"""
        assert main([str(_run(tmp_path)), "--material", str(tmp_path / "m.txt")]) == 0

        hands = (tmp_path / "m.txt").read_text(encoding="utf-8").partition("# すべての手")[2]
        assert hands.count("鐘が鳴った。") == 1 and "E1 [1 日目] 鐘が鳴った。" in hands
        assert "ほかの手にも出た出来事: E1" in hands.partition("[te2]")[2]
        assert "E2 [1 日目] 雨が降った。" in hands

    @pytest.mark.parametrize(
        ("ending", "words"),
        [
            (
                {"forgotten_without_backstory": [forgotten(0, 3)]},
                "忘れたこと:\n  エイダ: 4 巡り目に、1 巡り目までの出来事 3 件を忘れた\n",
            ),
            ({"forgotten_without_backstory": []}, "忘れたこと: 0 回\n"),
            ({}, "忘れたこと: 記録に無い\n"),
        ],
    )
    def test_forgotten_ranges_are_told_to_the_reader(self, ending: dict[str, Any], words: str, tmp_path: Path) -> None:
        """いきさつ無しで忘れた範囲は、だれの、どの巡りまでの出来事かが材料に出る。数えて 0 の run と、数えていない前の run は分かれる。"""
        run = record_run(tmp_path / "r", {"a": CHOOSING}, {}, ending=ending)

        assert main([str(run), "--material", str(tmp_path / "m.txt")]) == 0

        assert f"いきさつ無しで古い出来事を{words}" in (tmp_path / "m.txt").read_text(encoding="utf-8")


class TestWrittenPartsOfThePage:
    """--written が、AI の書いた文を 5 つの欄に入れ、記録に無い引用と形の違うものを断ることを保証する。"""

    def _write(self, tmp_path: Path, **sections: Any) -> Path:
        path = tmp_path / "written.json"
        empty: dict[str, Any] = {
            name: [] for name in ("overview", "turning_points", "interesting", "world_to_fix", "agents_to_fix")
        }
        path.write_text(json.dumps({**empty, **sections}, ensure_ascii=False), encoding="utf-8")
        return path

    def _point(self, hand: str = "te1", words: str = _THOUGHT, **more: str) -> dict[str, Any]:
        return {"title": "題", "confirmed": "確かめた文", "quotes": [{"hand": hand, "words": words}], **more}

    def _words(self, run: Path) -> str:
        html = (run / "analysis.html").read_text(encoding="utf-8")
        return unescape(re.sub(r"<[^>]+>", "", html.partition("<main>")[2].partition("<script")[0]))

    def test_points_are_shown_with_who_said_it_and_what_is_a_guess(self, tmp_path: Path) -> None:
        """書いた文は欄に入り、推測と直し方の案は見出しが付き、引用には心の声や発言の別と、だれの何巡り目かが記録から付く。直したい所は、世界の側とエージェントの側に分かれる。空の欄は、挙げるものが無かったと出る。"""
        run = _run(tmp_path)
        written = self._write(
            tmp_path,
            overview=[self._point(guess="見立て")],
            world_to_fix=[self._point("te2", "扉は開かなかった。", proposal="扉の文を直す")],
        )

        assert main([str(run), "--written", str(written)]) == 0

        text = self._words(run)
        assert "どんな run だったか AI が書いた題確かめた文" in text
        assert f"「{_THOUGHT}」 心の声、1 巡り目 アン推測: 見立て" in text
        world, _, agents = text.partition("直したい所: 世界の側")[2].partition("直したい所: エージェントの側")
        assert "「扉は開かなかった。」 本人に出た文、1 巡り目 ベン直し方の案: 扉の文を直す" in world
        assert agents.startswith(" AI が書いた挙げるものは無かった。")
        assert "まだ書いていない" not in text

    @pytest.mark.parametrize(
        ("hand", "words", "said_as"),
        [
            ("te1", "誰かいるか", "発言"),
            ("te1", "扉を調べる", "メモ"),
            ("te2", "雨が降った。", "読んだプロンプト"),
            ("kaki1", "鐘の音", "書き起こした記憶"),
        ],
    )
    def test_quote_says_where_the_words_were(self, tmp_path: Path, hand: str, words: str, said_as: str) -> None:
        """発言、メモ、読んだプロンプト、書き起こした記憶からも引用でき、どれから取ったかが付く。"""
        run = _run(tmp_path)

        assert main([str(run), "--written", str(self._write(tmp_path, interesting=[self._point(hand, words)]))]) == 0

        assert f"「{words}」 {said_as}、1 巡り目" in self._words(run)

    @pytest.mark.parametrize(
        ("point", "error"),
        [
            ({"quotes": [{"hand": "te1", "words": "言っていない文"}]}, "te1 の記録に「言っていない文」は無い"),
            ({"quotes": [{"hand": "te2", "words": _THOUGHT}]}, f"te2 の記録に「{_THOUGHT}」は無い"),
            ({"quotes": [{"hand": "te9", "words": _THOUGHT}]}, "te9 の記録に"),
            ({"quotes": []}, "元の手の引用 (quotes) が無い"),
            ({"quotes": [{"hand": "te1", "words": " "}]}, "は短すぎる"),
            ({"quotes": [{"hand": "te1", "words": "静"}]}, "引用「静」は短すぎる"),
            ({"quotes": [{"hand": "te1", "words": "9/16"}]}, "引用「9/16」は短すぎる"),
            ({"quotes": [{"hand": "te1"}]}, "引用の欄は hand と words"),
            ({"quotes": [{"hand": ["te1"], "words": _THOUGHT}]}, "hand は手の番号 1 つ、words は文 1 つ"),
            ({"quotes": [{"hand": "te1", "words": [_THOUGHT]}]}, "hand は手の番号 1 つ、words は文 1 つ"),
            ({"confirmed": " "}, "文が空か、文でない"),
            ({"memo": "x"}, "欄は confirmed, quotes, title と、推測があれば guess"),
        ],
    )
    def test_what_the_record_does_not_hold_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], point: dict[str, Any], error: str
    ) -> None:
        """その手の記録に無い引用、無い手、引用の無いもの、1 文字や数字だけの引用、番号や文でない引用、空の文、知らない欄は、場所を挙げて断り、画面は作らない。ほかの人の手にある文でも断る。"""
        run = _run(tmp_path)
        written = self._write(tmp_path, turning_points=[self._point(), {**self._point(), **point}])

        assert main([str(run), "--written", str(written)]) == 2

        shown = capsys.readouterr().err
        assert "turning_points の 2 つめ" in shown and error in shown
        assert not (run / "analysis.html").exists()

    def test_place_to_fix_needs_a_proposal(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """直したい所に直し方の案が無ければ断る。"""
        assert main([str(_run(tmp_path)), "--written", str(self._write(tmp_path, agents_to_fix=[self._point()]))]) == 2

        assert "agents_to_fix の 1 つめ: 欄は confirmed, proposal, quotes, title" in capsys.readouterr().err

    @pytest.mark.parametrize("text", ["{", "[]", '{"overview": []}'])
    def test_file_of_another_shape_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
    ) -> None:
        """JSON として読めないものと、5 つの欄がそろっていないものは、ファイルの名前を挙げて断る。"""
        (tmp_path / "written.json").write_text(text, encoding="utf-8")

        assert main([str(_run(tmp_path)), "--written", str(tmp_path / "written.json")]) == 2

        assert "written.json" in capsys.readouterr().err
