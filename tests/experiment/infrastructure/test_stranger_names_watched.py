from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ai_rpg_world.eventing import new_event_stamp
from ai_rpg_world.experiment.infrastructure.stranger_names_watched import StrangerNamesWatched
from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
from ai_rpg_world.game_world.domain.action.built_in_attempts import IntroductionAttempt, SpeechAttempt
from ai_rpg_world.game_world.domain.action.introduction_words import IntroductionWords
from ai_rpg_world.game_world.domain.action.speech import OrdinaryVoice, SpeechContent
from ai_rpg_world.game_world.domain.declaration.object_and_item.state_value import (
    NothingWritten,
    TextBody,
    WrittenText,
)
from ai_rpg_world.game_world.domain.objects_and_items.object_state import TextWrittenEvent
from ai_rpg_world.game_world.domain.people.names_known_by_person import PersonLearnedNameEvent
from ai_rpg_world.game_world.domain.perception.people_present import PeopleWhoWereThere
from ai_rpg_world.game_world.domain.value_object import ObjectId, PersonId, SpotId, StateKeyId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts.occupant import PersonBody
from ai_rpg_world.game_world.domain.world_records.latest_actions import PersonActedEvent
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario, load_scenario

_SCENARIOS = Path(__file__).resolve().parents[3] / "data" / "scenarios"
_ADA, _RIO = PersonId("ada"), PersonId("rio")
_RIO_LOOKS = "日に焼けた手をした、寡黙そうな三十代の人"


def _acted(attempt: ActionAttempt) -> PersonActedEvent:
    return PersonActedEvent(
        **new_event_stamp(),
        world_id=WorldId("world"),
        attempt=attempt,
        at_spot=SpotId("shipwreck_beach"),
        actor_as=PersonBody(_RIO),
        item_specs={},
        present=PeopleWhoWereThere(),
        at=WorldTick(0),
    )


def _said(words: str) -> PersonActedEvent:
    return _acted(SpeechAttempt(_RIO, OrdinaryVoice(), SpeechContent(words)))


def _wrote(words: str) -> TextWrittenEvent:
    return TextWrittenEvent(
        **new_event_stamp(),
        object_id=ObjectId("camp_notice_board"),
        key=StateKeyId("note"),
        before=NothingWritten(),
        after=WrittenText(TextBody(words), _RIO, WorldTick(0)),
    )


def _island_with(tmp_path: Path, file: str, written: str, instead: str) -> LoadedScenario:
    shutil.copytree(_SCENARIOS / "common", tmp_path / "common")
    shutil.copy(_SCENARIOS / "survival_island_v5_coop.yaml", tmp_path)
    changed = tmp_path / file
    changed.write_text(changed.read_text(encoding="utf-8").replace(written, instead), encoding="utf-8")
    return load_scenario(tmp_path / "survival_island_v5_coop.yaml")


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

    @pytest.mark.parametrize(
        "line",
        [
            "「リオ」を介抱した。",
            "「リオ」に囁いた: 「やあ」",
            "あなたは「リオ」に向かって言った: 「やあ」",
            '"薬": 「リオ」',
        ],
    )
    def test_name_the_world_puts_in_brackets_is_returned(self, island: LoadedScenario, line: str) -> None:
        """行為の相手や選べる候補として「」で囲まれた名前は、誰かが同じ「リオ」だけを口にして書いたあとでも返す。"""
        watched = StrangerNamesWatched(island)
        watched.receive([_said("リオ"), _wrote("リオ")])

        assert watched.lines_naming_strangers(_ADA, [line]) == [line]

    @pytest.mark.parametrize(
        ("before", "after"),
        [
            ("背の高い人が「", "」と言った。"),
            ("遠くで背の高い人が「", "」と叫んだ。"),
            ("- 背の高い人があなたに向かって「", "」と言った。"),
            ("あなたは言った: 「", "」"),
        ],
    )
    def test_name_in_words_really_spoken_is_not_returned(self, island: LoadedScenario, before: str, after: str) -> None:
        """リオの名前を含む発言は、口にされたあとは、聞こえた文でも言った文でも返さない。口にされる前の同じ文は返す。"""
        watched = StrangerNamesWatched(island)
        heard = f"{before}リオ、こっちだ{after}"

        assert watched.lines_naming_strangers(_ADA, [heard]) == [heard]
        watched.receive([_said("リオ、こっちだ")])
        assert watched.lines_naming_strangers(_ADA, [heard]) == []

    def test_name_given_in_an_introduction_is_not_returned(self, island: LoadedScenario) -> None:
        """名乗りに添えた言葉の中の名前は、口にされたあとは返さない。"""
        watched = StrangerNamesWatched(island)
        watched.receive([_acted(IntroductionAttempt(_RIO, IntroductionWords(SpeechContent("リオの弟です"))))])

        assert watched.lines_naming_strangers(_ADA, ["若い人が「リオの弟です」と名乗った。"]) == []

    def test_only_the_spoken_words_are_left_out_of_the_line(self, island: LoadedScenario) -> None:
        """リオの名前を含む発言のあった行でも、話し手をリオと名前で書いていれば返す。"""
        watched = StrangerNamesWatched(island)
        watched.receive([_said("リオだ")])

        assert watched.lines_naming_strangers(_ADA, ["リオが「リオだ」と言った。"]) == ["リオが「リオだ」と言った。"]

    def test_name_in_words_really_written_is_not_returned(self, island: LoadedScenario) -> None:
        """貼り紙に書かれた複数行の文の中の名前は、書かれたあとは返さない。書かれる前の同じ文は、名前の出た行だけを返す。"""
        watched = StrangerNamesWatched(island)
        shown = "掲示板がある。\n書き置き: 浜で待つ\nリオへ"

        assert watched.lines_naming_strangers(_ADA, [shown]) == ["リオへ"]
        watched.receive([_wrote("浜で待つ\nリオへ")])
        assert watched.lines_naming_strangers(_ADA, [shown]) == []

    def test_longer_writing_that_begins_with_a_shorter_one_is_not_returned(self, island: LoadedScenario) -> None:
        """「リオ」と書いたあとで「リオとカイへ」と書き直した書き置きは、全部が書かれた言葉なので返さない。"""
        watched = StrangerNamesWatched(island)
        watched.receive([_wrote("リオ"), _wrote("リオとカイへ")])

        assert watched.lines_naming_strangers(_ADA, ["書き置き: リオとカイへ"]) == []

    def test_line_after_written_words_of_many_lines_is_returned_as_it_is(self, island: LoadedScenario) -> None:
        """複数行の書き置きの下の行に、書かれていない名前が出ると、その行をそのまま返す。"""
        watched = StrangerNamesWatched(island)
        watched.receive([_wrote("浜で待つ\nリオへ")])

        shown = "書き置き: 浜で待つ\nリオへ\nカイが来た。"
        assert watched.lines_naming_strangers(_ADA, [shown]) == ["カイが来た。"]

    def test_written_name_shown_with_nothing_around_it_does_not_hide_the_name_elsewhere(self, tmp_path: Path) -> None:
        """書かれた文だけを出す掲示板に「リオ」と書かれても、ほかの行に出たリオの名前は返す。"""
        watched = StrangerNamesWatched(
            _island_with(tmp_path, "survival_island_v5_coop.yaml", "書き置き: {written}", "{written}")
        )
        watched.receive([_wrote("リオ")])

        assert watched.lines_naming_strangers(_ADA, ["リオが来た。"]) == ["リオが来た。"]

    def test_world_with_name_tags_is_not_watched(self, tmp_path: Path) -> None:
        """名札のある世界では、初対面の相手の名前も見えてよいので、返さない。"""
        watched = StrangerNamesWatched(
            _island_with(tmp_path, "common/ja_default.yaml", "name_tags: false", "name_tags: true")
        )

        assert watched.wears_name_tags
        assert watched.lines_naming_strangers(_ADA, ["リオが来た。"]) == []

    def test_part_of_another_katakana_word_is_not_a_name(self, island: LoadedScenario) -> None:
        """「シナリオ」の中の「リオ」は、名前として返さない。"""
        assert StrangerNamesWatched(island).lines_naming_strangers(_ADA, ["このシナリオの目的"]) == []

    def test_turn_that_names_a_stranger_without_showing_the_looks_is_counted(self, island: LoadedScenario) -> None:
        """知らない相手が見た目ではなく名前だけで出たターンも、1 ターンと数える。漏れを見つけたのに、見ていないとは出さない。"""
        watched = StrangerNamesWatched(island)
        watched.lines_naming_strangers(_ADA, ["リオが来た。"])

        assert watched.turns_seeing_strangers == 1

    def test_turns_are_counted_only_when_a_stranger_is_in_sight(self, island: LoadedScenario) -> None:
        """名前を知らない相手の見た目が出た文だけを、1 ターンと数える。"""
        watched = StrangerNamesWatched(island)
        watched.lines_naming_strangers(_ADA, ["波の音がする。"])
        watched.lines_naming_strangers(_ADA, [f"{_RIO_LOOKS}がいる。", f"{_RIO_LOOKS}が拾った。"])

        assert watched.turns_seeing_strangers == 1
