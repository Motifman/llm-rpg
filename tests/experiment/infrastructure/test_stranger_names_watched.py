from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.eventing import new_event_stamp
from ai_rpg_world.experiment.infrastructure.stranger_names_watched import StrangerNamesWatched
from ai_rpg_world.game_world.domain.people.names_known_by_person import PersonLearnedNameEvent
from ai_rpg_world.game_world.domain.value_object import PersonId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario, load_scenario

_SCENARIOS = Path(__file__).resolve().parents[3] / "data" / "scenarios"
_ADA, _RIO = PersonId("ada"), PersonId("rio")
_RIO_LOOKS = "日に焼けた手をした、寡黙そうな三十代の人"


@pytest.fixture(scope="module")
def island() -> LoadedScenario:
    return load_scenario(_SCENARIOS / "survival_island_v5_coop.yaml")


class TestStrangerNamesWatched:
    """StrangerNamesWatched が、読む人が名前を知らない相手の名前の出た行だけを返すことを保証する。"""

    def test_line_with_the_name_of_a_stranger_is_returned(self, island: LoadedScenario) -> None:
        """互いを知らずに始まる無人島で、エイダへの文にリオの名前があると、その行だけを返す。"""
        texts = ("浜に打ち上げられた。\n  リオが流木を拾った。", "波の音がする。")

        assert StrangerNamesWatched(island).lines_naming_strangers(_ADA, texts) == ["リオが流木を拾った。"]

    def test_own_name_is_not_returned(self, island: LoadedScenario) -> None:
        """読む本人の名前は返さない。"""
        assert StrangerNamesWatched(island).lines_naming_strangers(_RIO, ["あなたはリオ。"]) == []

    def test_name_known_at_start_is_not_returned(self) -> None:
        """最初から知り合いの廃坑のハルへの文では、ミオの名前は返さず、初対面のゲンの名前は返す。"""
        watched = StrangerNamesWatched(load_scenario(_SCENARIOS / "mine_village_v2.yaml"))

        assert watched.lines_naming_strangers(PersonId("haru"), ["ミオが来た。", "ゲンが来た。"]) == ["ゲンが来た。"]

    def test_learned_name_is_returned_only_to_those_who_have_not_learned_it(self, island: LoadedScenario) -> None:
        """エイダがリオの名前を知ると、エイダへの文では返さなくなる。知ったのはエイダだけなので、カイへの文では返す。"""
        watched = StrangerNamesWatched(island)
        watched.receive([PersonLearnedNameEvent(**new_event_stamp(), knower=_ADA, known=_RIO)])

        assert watched.lines_naming_strangers(_ADA, ["リオが来た。"]) == []
        assert watched.lines_naming_strangers(PersonId("kai"), ["リオが来た。"]) == ["リオが来た。"]

    @pytest.mark.parametrize("line", ["誰かが「リオ、こっちだ」と言った。", "貼り紙に『リオへ』とある。"])
    def test_name_in_heard_or_quoted_words_is_not_returned(self, island: LoadedScenario, line: str) -> None:
        """「」や『』の中の名前は、口にされたり書かれたりした言葉なので返さない。"""
        assert StrangerNamesWatched(island).lines_naming_strangers(_ADA, [line]) == []

    def test_part_of_another_katakana_word_is_not_a_name(self, island: LoadedScenario) -> None:
        """「シナリオ」の中の「リオ」は、名前として返さない。"""
        assert StrangerNamesWatched(island).lines_naming_strangers(_ADA, ["このシナリオの目的"]) == []

    def test_turns_are_counted_only_when_a_stranger_is_in_sight(self, island: LoadedScenario) -> None:
        """名前を知らない相手の見た目が出た文だけを、1 ターンと数える。"""
        watched = StrangerNamesWatched(island)
        watched.lines_naming_strangers(_ADA, ["波の音がする。"])
        watched.lines_naming_strangers(_ADA, [f"{_RIO_LOOKS}がいる。", f"{_RIO_LOOKS}が拾った。"])

        assert watched.turns_seeing_strangers == 1
