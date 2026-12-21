from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from tests.experiment.infrastructure.test_game_world_play_monsters_come_and_go import _play
from tests.experiment.infrastructure.test_game_world_play_status_effects import _ByPerson

_MINE = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_WORDS = "先に峠を見てくる"
_SAID = f"あなたは言った: 「{_WORDS}」"
_LEAVES = ("travel_to", {"destination": "雪の峠道"})


def _own_lines(root: Path, moves: list[tuple[str, dict[str, Any]]], rounds: int) -> list[str]:
    choosing = _ByPerson({"ミオ": moves})
    _play(_MINE, root, choosing, rounds=rounds, resuming=False, turns_at_once=False)
    return [re.sub(r"^- \[[^\]]*\] ", "", line) for line in choosing.prompts["ミオ"][-1].splitlines()]


@pytest.mark.parametrize(
    ("tool_name", "arguments", "action"),
    [
        ("travel_to", {"destination": "雪の峠道"}, "[行動] 「北の竪坑口」から「雪の峠道」へ向かって出発した"),
        ("wait", {}, "[行動] その場で待機した"),
        ("interact", {"target": "ハル", "how": "荷から何かを抜き取る"}, "[行動] 「ハル」に対して荷から何かを抜き取る"),
    ],
    ids=["travels", "stays", "operates"],
)
def test_person_remembers_what_they_said_before_the_action(
    tmp_path: Path, tool_name: str, arguments: dict[str, Any], action: str
) -> None:
    """run の配線で、ミオが一言を添えて行く・待つ・操作すると、ミオの【直近の出来事】で、言った言葉がその行動の行のすぐ前に 1 回だけ並ぶ (#2694)。"""
    lines = _own_lines(tmp_path, [(tool_name, {**arguments, "say_inline": _WORDS})], rounds=8)

    assert lines[lines.index(_SAID) + 1] == action
    assert sum(_WORDS in line for line in lines) == 1


def test_words_said_to_nobody_are_remembered_as_speaking_is(tmp_path: Path) -> None:
    """峠に 1 人でいるミオが、話すで言った言葉も、待つに添えた一言も、同じ「あなたは言った: 「…」」で残り、誰にも言わなかったとは出ない (#2694)。"""
    lines = _own_lines(
        tmp_path,
        [
            _LEAVES,
            ("speak", {"reach": "ふつうの声で話す", "content": "誰もいないか"}),
            ("wait", {"say_inline": _WORDS}),
        ],
        rounds=20,
    )

    assert "[行動] あなたは言った: 「誰もいないか」" in lines
    assert lines[lines.index(_SAID) + 1] == "[行動] その場で待機した"
    assert not any("誰にも言わなかった" in line for line in lines)
