from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.game_world.domain.exception.world_design_exception import WorldDesignFlawsException
from tests.game_world.support.observatory_scenario import OBSERVATORY, load_observatory

_BOARD_TEXT = "              text: 位置表示盤には、食堂に {hall} 人、機関室に {engine} 人と出ている。\n"
_NAMES_IN_HALL = (
    "{ people_names: { where: { is_at_spot: { who: each_person, spot: hall } } },"
    ' written_as: "{names}がいる。", when_empty: 誰もいない。 }'
)
_ROSTER_READ = "                written: { object_value: duty_roster.note, when_empty: まだ何も書かれていない }\n"


def _refusal(tmp_path: Path, old: str, new: str) -> str:
    assert old in OBSERVATORY
    return _refusal_of(tmp_path, OBSERVATORY.replace(old, new, 1))


def _refusal_of(tmp_path: Path, text: str) -> str:
    with pytest.raises(WorldDesignFlawsException) as raised:
        load_observatory(tmp_path, text)
    return str(raised.value)


class TestReadingTextWithWorldValues:
    """シナリオの読み込みが、文の穴と reads の食い違い、when_empty の欠落と余分を、その欄の場所を付けて止めることを保証する。"""

    def test_observatory_loads(self, tmp_path: Path) -> None:
        """穴と reads が対応し、書いた文の読み方に when_empty がある観測所は、そのまま読み込める。"""
        load_observatory(tmp_path)

    def test_hole_without_a_read_stops_loading(self, tmp_path: Path) -> None:
        """位置表示盤の文に reads に無い {kitchen} を書くと、success_text の場所を付けて読み込みが止まる。"""
        refusal = _refusal(
            tmp_path, _BOARD_TEXT, _BOARD_TEXT.replace("人と出ている", "人、台所に {kitchen} 人と出ている")
        )

        assert "read_board.success_text" in refusal
        assert "kitchen" in refusal

    def test_read_without_a_hole_stops_loading(self, tmp_path: Path) -> None:
        """位置表示盤の文から {engine} の穴を消し、engine の読み方だけを残すと、読み込みが止まる。"""
        refusal = _refusal(tmp_path, _BOARD_TEXT, "              text: 位置表示盤には、食堂に {hall} 人と出ている。\n")

        assert "read_board.success_text" in refusal
        assert "engine" in refusal

    def test_written_text_read_without_when_empty_stops_loading(self, tmp_path: Path) -> None:
        """空になりうる当番表の文を when_empty なしで読むと、読み込みが止まる。"""
        refusal = _refusal(tmp_path, _ROSTER_READ, "                written: { object_value: duty_roster.note }\n")

        assert "write_note.success_text" in refusal
        assert "when_empty" in refusal

    def test_when_empty_on_a_people_count_stops_loading(self, tmp_path: Path) -> None:
        """必ず値がある人数の読み方に when_empty を書くと、読み込みが止まる。"""
        refusal = _refusal(
            tmp_path,
            "                hall: { people_count: { where: { is_at_spot: { who: each_person, spot: hall } } } }\n",
            "                hall: { people_count: { where: { is_at_spot: { who: each_person, spot: hall } } }, when_empty: 誰もいない }\n",
        )

        assert "read_board.success_text" in refusal
        assert "when_empty" in refusal

    def test_person_in_a_look_stops_loading(self, tmp_path: Path) -> None:
        """場面を組むときには本人がいないので、当番表の見え方に {actor} を書くと、その見え方の場所を付けて読み込みが止まる。"""
        refusal = _refusal(
            tmp_path,
            "              text: 「{written}」と書いてある\n",
            "              text: 「{written}」と{actor}が書いた\n",
        )

        assert "looks[0].text" in refusal

    def test_read_about_the_actor_in_a_look_stops_loading(self, tmp_path: Path) -> None:
        """見え方の読み方が本人 (actor) の居場所で人を選ぶと、場面を組むときに本人がいないので、読み込みが止まる。"""
        refusal = _refusal(
            tmp_path,
            "                written: { object_value: duty_roster.note, when_empty: 何も書かれていない }\n",
            "                written: { people_count: { where: { is_at_spot: { who: actor, spot: hall } } } }\n",
        )

        assert "looks[0].text" in refusal

    def test_people_names_in_a_look_stops_loading(self, tmp_path: Path) -> None:
        """当番表の見え方に、食堂にいる人の名前を並べる読み方を書くと、見え方は人の名前を当てられないので、その見え方の場所を付けて読み込みが止まる。"""
        refusal = _refusal(
            tmp_path,
            "                written: { object_value: duty_roster.note, when_empty: 何も書かれていない }\n",
            f"                written: {_NAMES_IN_HALL}\n",
        )

        assert "looks[0]" in refusal
        assert "cannot name people" in refusal

    def test_people_names_without_when_empty_stops_loading(self, tmp_path: Path) -> None:
        """名前を並べる読み方に when_empty を書かないと、誰も選ばれないときの文が無いので、読み込みが止まる。"""
        refusal = _refusal(
            tmp_path,
            _ROSTER_READ,
            f"                written: {_NAMES_IN_HALL.replace(', when_empty: 誰もいない。', '')}\n",
        )

        assert "write_note.success_text" in refusal
        assert "when_empty" in refusal

    @pytest.mark.parametrize(
        "kind",
        [
            pytest.param("{ kind: flag, initial: false }", id="flag"),
            pytest.param("{ kind: { choice: [day, night] }, initial: day }", id="choice"),
        ],
    )
    def test_object_value_of_a_key_without_words_stops_loading(self, tmp_path: Path, kind: str) -> None:
        """旗や選択肢の鍵を object_value で読むと、値に言葉が無いので、その読み方の場所を付けて読み込みが止まる。"""
        text = OBSERVATORY.replace(
            "          note: { kind: written_text, initial: null }\n",
            f"          note: {{ kind: written_text, initial: null }}\n          shift: {kind}\n",
        )
        refusal = _refusal_of(
            tmp_path, text.replace(_ROSTER_READ, "                written: { object_value: duty_roster.shift }\n", 1)
        )

        assert "write_note.success_text" in refusal
        assert "duty_roster.shift" in refusal

    @pytest.mark.parametrize(
        "read",
        [
            pytest.param("{ when_empty: 無い }", id="neither"),
            pytest.param(
                "{ people_count: { where: { is_at_spot: { who: each_person, spot: hall } } }, object_value: duty_roster.note }",
                id="both",
            ),
        ],
    )
    def test_read_that_is_not_one_kind_stops_loading(self, tmp_path: Path, read: str) -> None:
        """people_count と object_value のどちらも無い、または両方ある読み方は、その場所を付けて読み込みが止まる。"""
        refusal = _refusal(tmp_path, _ROSTER_READ, f"                written: {read}\n")

        assert "write_note.success_text" in refusal
        assert "a read is one of" in refusal

    def test_hole_in_a_plain_success_text_stops_loading_at_that_field(self, tmp_path: Path) -> None:
        """reads を書かない素の success_text に {kitchen} を書くと、操作ではなく success_text の場所を付けて読み込みが止まる。"""
        refusal = _refusal(
            tmp_path,
            "            success_text:\n              text: 当番表には「{written}」とある。\n              reads:\n"
            + _ROSTER_READ,
            '            success_text: "{kitchen}を読んだ。"\n',
        )

        assert "read_roster.success_text" in refusal
