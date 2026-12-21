from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from tests.experiment.infrastructure.test_game_world_play_monsters_come_and_go import _play
from tests.experiment.infrastructure.test_game_world_play_status_effects import _ByPerson

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_HEADING = "あなたの票:"
_FOR_HARU = '  籠に乗る人: "ハル" に入れた。入れ直しはできない。'
_ABSTAINED = "  今夜の見張り: 棄権した。入れ直しはできない。"
_VOTES = """
group_decisions:
  rider:
    name: 籠に乗る人
    abstain_allowed: false
    reveals_ballots: false
    voters: { where: { all_of: [] } }
    choices: { where: { all_of: [] } }
    when_decided: { announcement: "籠に乗る人は{chosen}に決まった。", effect: no_effect }
    when_undecided: { announcement: 籠に乗る人は決まらなかった。, effect: no_effect }
  watch:
    name: 今夜の見張り
    abstain_allowed: true
    reveals_ballots: true
    voters: { where: { all_of: [] } }
    choices: { where: { all_of: [] } }
    when_decided: { announcement: "見張りは{chosen}に決まった。", effect: no_effect }
    when_undecided: { announcement: 見張りは決まらなかった。, effect: no_effect }
"""
_HAPPENINGS = """happenings:
  both_votes_start:
    condition: { tick_at_least: 1 }
    once: true
    effect:
      sequence:
        steps:
          - start_group_decision: { decision: rider }
          - start_group_decision: { decision: watch }
"""
_HARU_DIES = """  haru_dies:
    condition: { tick_at_least: 5 }
    once: true
    effect: { kill: { who: { named: haru } } }
"""
_MURMURS = ("speak", {"reach": "ふつうの声で話す", "content": "ふむ"})


def _prompts(root: Path, happenings: str, moves: dict[str, list[tuple[str, dict[str, str]]]]) -> dict[str, list[str]]:
    shutil.copytree(_SCENARIOS / "common", root / "common")
    mine = (_SCENARIOS / "mine_village_v2.yaml").read_text(encoding="utf-8")
    assert mine.count("\nhappenings:\n") == 1
    path = root / "mine.yaml"
    path.write_text(mine.replace("\nhappenings:\n", f"\n{happenings}") + _VOTES, encoding="utf-8")
    choosing = _ByPerson(moves)
    _play(path, root, choosing, rounds=7, resuming=False, turns_at_once=False)
    return choosing.prompts


def _votes_offered(prompt: str) -> list[str]:
    return [line.split(":")[0] for line in prompt.splitlines() if line.startswith("vote ")]


@pytest.fixture()
def moves() -> dict[str, list[tuple[str, dict[str, str]]]]:
    return {
        "ミオ": [
            _MURMURS,
            ("vote", {"decision": "籠に乗る人", "choice": "ハル"}),
            ("vote", {"decision": "今夜の見張り"}),
            *[_MURMURS] * 9,
        ],
        "ハル": [_MURMURS] * 12,
    }


class TestOwnBallotsInTheScene:
    """run の配線で、票を入れ終えた決めごとが【選べる操作】から消え、本人の場面にだけ自分の票が出ることを保証する (#2699)。"""

    def test_each_decision_leaves_the_choices_once_the_ballot_is_cast(
        self, tmp_path: Path, moves: dict[str, list[tuple[str, dict[str, str]]]]
    ) -> None:
        """2 つの決めごとが同時に開いているとき、ミオが片方でハルに入れ、もう片方で棄権すると、入れたものから順に【選べる操作】の投票が減り、「あなたの票」に入れた先と棄権したことが並ぶ。票を伏せる投票でも本人には見え、そばのハルのプロンプトには出ない。"""
        prompts = _prompts(tmp_path, _HAPPENINGS, moves)
        before, after_one, after_both = prompts["ミオ"][1:4]

        assert _votes_offered(before) == ['vote "籠に乗る人"', 'vote "今夜の見張り"'] and _HEADING not in before
        assert _votes_offered(after_one) == ['vote "今夜の見張り"']
        assert f"\n{_HEADING}\n{_FOR_HARU}\n\n" in after_one
        assert _votes_offered(after_both) == []
        assert f"\n{_HEADING}\n{_FOR_HARU}\n{_ABSTAINED}\n\n" in after_both
        assert not any(_HEADING in prompt for prompt in prompts["ハル"])

    def test_returned_ballot_is_offered_again_and_no_longer_shown(
        self, tmp_path: Path, moves: dict[str, list[tuple[str, dict[str, str]]]]
    ) -> None:
        """ミオが票を入れたハルが死んで票が戻ると、その決めごとの票は「あなたの票」から消えて【選べる操作】に戻り、棄権したほうはそのまま残る。"""
        prompts = _prompts(tmp_path, _HAPPENINGS + _HARU_DIES, moves)
        last = prompts["ミオ"][-1]

        assert any(_FOR_HARU in prompt for prompt in prompts["ミオ"])
        assert _votes_offered(last) == ['vote "籠に乗る人"']
        assert f"\n{_HEADING}\n{_ABSTAINED}\n\n" in last
