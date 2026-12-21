from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from tests.experiment.infrastructure.test_game_world_play_monsters_come_and_go import _play
from tests.experiment.infrastructure.test_game_world_play_status_effects import _ByPerson

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_HARU, _MIO, _GEN, _SAYO = "ハル", "ミオ", "ゲン", "サヨ"
_MIO_TO_GEN = "工具袋を腰に下げた若い女の子"
_WORDS = "ちょっと行ってくる"
_SHAFT_HEAD = (
    "    atmosphere: { lighting: bright, outdoor: true, temperature: cold,"
    " ambient_sound: 竪坑の底から吹き上がる冷たい風の音 }\n"
)
_HOIST = """\
    sections:
      hoist:
        name: 吊り籠
        reachable_objects: [winch]
        access:
          enter_label: 吊り籠に乗る
          leave_label: 吊り籠から降りる
          enter_text: 吊り籠に乗った。
          leave_text: 吊り籠から降りた。
          perceived_as: { witness: { clear: "{actor}が吊り籠に乗り降りした。" }, sound: null }
    objects:
      winch:
        name: 巻き上げ機
        description: 吊り籠を峠まで運ぶ巻き上げ機。
        interactions:
          wind:
            display_label: 吊り籠を動かす
            precondition: { all_of: [], failure_text: うまくいかなかった。 }
            effect:
              for_everyone:
                people:
                  where:
                    is_in_section: { who: each_person, section: hoist }
                effect: { teleport: { who: each_person, to: snow_pass } }
            success_text: 吊り籠が峠へ動き出した。
            perceived_as: { witness: { clear: "{actor}が巻き上げ機を回した。" }, sound: null }
"""
_RIDES = ("set_sub_location", {"move": "吊り籠に乗る"})
_GETS_OFF = ("set_sub_location", {"move": "吊り籠から降りる"})
_WINDS = ("interact", {"target": "巻き上げ機", "how": "吊り籠を動かす"})
_LEAVES = ("travel_to", {"destination": "雪の峠道"})
_WAITS = ("wait", {})
_Move = tuple[str, dict[str, str]]


def _saying(move: _Move) -> _Move:
    name, arguments = move
    return name, {**arguments, "say_inline": _WORDS}


def _shaft_head_with_a_hoist(root: Path) -> Path:
    """ハル・ミオ・ゲンが北の竪坑口に、サヨが隣の雪の峠道にいる廃坑の山村。竪坑口に、乗った人を峠へ運ぶ吊り籠がある。"""
    shutil.copytree(_SCENARIOS / "common", root / "common")
    mine = (_SCENARIOS / "mine_village_v2.yaml").read_text(encoding="utf-8")
    for old, new in (
        (_SHAFT_HEAD, _SHAFT_HEAD + _HOIST),
        ("初老の男\n    spawn_spot: south_adit_mouth\n", "初老の男\n    spawn_spot: north_shaft_head\n"),
        ("若い娘\n    spawn_spot: south_adit_mouth\n", "若い娘\n    spawn_spot: snow_pass\n"),
    ):
        assert mine.count(old) == 1
        mine = mine.replace(old, new)
    path = root / "mine.yaml"
    path.write_text(mine, encoding="utf-8")
    return path


def _prompts_when(root: Path, moves: dict[str, list[_Move]], rounds: int = 9) -> dict[str, str]:
    """全員が最後に受け取ったプロンプト。【直近の出来事】は溜まるので、run のあいだに届いたものが並ぶ。"""
    choosing = _ByPerson(moves)
    _play(_shaft_head_with_a_hoist(root), root, choosing, rounds=rounds, resuming=False, turns_at_once=False)
    return {person: prompts[-1] for person, prompts in choosing.prompts.items()}


class TestInlineSpeechIsHeardWhereTheActionWasChosen:
    """run の配線で、行動に添えた一言が、その行動を選んだときにいた場所の人に聞こえることを保証する (#2690)。"""

    @pytest.mark.parametrize(
        ("moves_of_mio", "moves_of_haru"),
        [
            ([_saying(_LEAVES)], []),
            ([_saying(_RIDES)], []),
            ([_RIDES, _saying(_GETS_OFF)], []),
            ([_RIDES, _WAITS, _saying(_WINDS)], [_RIDES]),
            ([_saying(_WAITS)], []),
        ],
        ids=["travels", "enters_section", "leaves_section", "carried_away", "stays"],
    )
    def test_people_there_hear_it_and_people_elsewhere_do_not(
        self, tmp_path: Path, moves_of_mio: list[_Move], moves_of_haru: list[_Move]
    ) -> None:
        """ミオが道を行く・区画に乗る・降りる・籠に運ばれる・待つ行動に一言を添えると、竪坑口のハル (運ばれるときは一緒に籠にいる) とゲンには言葉が 1 回ずつ届き、隣の峠のサヨには、着いた先でも言葉は届かない。"""
        prompts = _prompts_when(tmp_path, {_MIO: moves_of_mio, _HARU: moves_of_haru})

        assert prompts[_HARU].count(f"{_MIO}が「{_WORDS}」と言った。") == 1
        assert prompts[_GEN].count(f"{_MIO_TO_GEN}が「{_WORDS}」と言った。") == 1
        assert _WORDS not in prompts[_SAYO]
        assert "誰かの話し声がした。" in prompts[_SAYO]

    @pytest.mark.parametrize(
        ("moves", "seen"),
        [
            ([_saying(_LEAVES)], f"{_MIO_TO_GEN}が〈北の竪坑口と雪の峠道の道〉を抜けて「雪の峠道」へ去っていった。"),
            ([_RIDES, _saying(_WINDS)], f"{_MIO_TO_GEN}が巻き上げ機を回した。"),
        ],
        ids=["travels", "carried_away"],
    )
    def test_words_come_before_the_action_they_were_added_to(
        self, tmp_path: Path, moves: list[_Move], seen: str
    ) -> None:
        """ゲンの【直近の出来事】には、ミオの一言が、ミオが去った・籠を動かした行の、すぐ前に並ぶ。"""
        prompt = _prompts_when(tmp_path, {_MIO: moves})[_GEN]

        lines = [re.sub(r"^- \[[^\]]*\] ", "", line) for line in prompt.splitlines()]
        assert lines[lines.index(seen) - 1] == f"{_MIO_TO_GEN}が「{_WORDS}」と言った。"
