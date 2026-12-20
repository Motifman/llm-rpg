from __future__ import annotations

import pytest

from tests.support.survival_island_play import IslandRun, play_island
from tests.support.survival_island_with_fewer_people import SURVIVAL_ISLAND

_NAMES = ("エイダ", "ノア", "リオ", "カイ")


class TestWhatPeopleKnowFromTheStart:
    """4 人が何を目指し、船について何を知って始まるかが、本物の run のプロンプトに出ることを保証する。"""

    @pytest.fixture(scope="class")
    def run(self) -> IslandRun:
        return play_island(SURVIVAL_ISLAND, {name: [] for name in _NAMES}, rounds=1)

    @pytest.mark.parametrize("name", _NAMES)
    def test_everyone_wants_to_leave_the_island_alive(self, run: IslandRun, name: str) -> None:
        """目的は 4 人とも「島を出て、生きて帰る。」で、船や狼煙のことは目的に書かれない。"""
        assert "島を出て、生きて帰る。" in run.system_prompts[name].splitlines()

    def test_only_kai_has_heard_when_the_ships_pass(self, run: IslandRun) -> None:
        """三日後とその翌日の朝に船が通ることは、カイのプロンプトにだけ出て、ほかの 3 人のプロンプトには船の通る話が出ない。"""
        whole = {name: run.system_prompts[name] + run.prompts[name][0][1] for name in _NAMES}

        heard = "難破の前に、乗組員から、三日後とその翌日の朝に別の船がこのあたりの沖を通ると聞いた。"
        assert heard in whole["カイ"]
        for name in ("エイダ", "ノア", "リオ"):
            assert "沖を通る" not in whole[name]
            assert "三日後" not in whole[name]
