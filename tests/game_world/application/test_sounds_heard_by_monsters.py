"""人に届けた音が獣の聞く音の帳簿にも書かれ、時間が進むと空になり、保存して開き直しても残ることを、廃坑の山村 v2 に獣を足した世界で保証する。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.action.attack_monster import AttackMonster, AttackMonsterCommand
from ai_rpg_world.game_world.application.action.carry_out_action import CarryOutAction
from ai_rpg_world.game_world.application.action.speak import Speak, SpeakCommand
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception, DeliverPerceptionCommand
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_perception_senses import WorldPerceptionSenses
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.built_in_attempts import AttackMonsterAttempt, SpeechAttempt
from ai_rpg_world.game_world.domain.action.speech import OrdinaryVoice, SpeechContent
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception import Noise, Notable, NotNoticedLater, SoundStimulus
from ai_rpg_world.game_world.domain.perception.perception_cause import HappeningFiring
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.sound import HeardSound, Loudness, SoundLevel
from ai_rpg_world.game_world.domain.value_object import DisplayName, MonsterId, PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.value_object.happening_id import HappeningId
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore, connect_world_file
from tests.game_world.support.mine_with_beasts import mine_with_beasts, mine_without_beasts
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.world_design_for_tests import clock_wording, half_hour_ticks_from_midnight

_WORLD = WorldId("world")
_GEN = PersonId("gen")
_TUNNEL, _REST = SpotId("north_tunnel"), SpotId("miners_rest")


@pytest.fixture(scope="module")
def design(tmp_path_factory: pytest.TempPathFactory) -> WorldDesign:
    return mine_with_beasts(tmp_path_factory.mktemp("scenarios"))


class _Mine:
    """ゲンが北の坑道にいる世界を、file の world.sqlite に作る。"""

    def __init__(self, design: WorldDesign, path: Path, *, create: bool = True) -> None:
        self.design = design
        if create:
            store = SqliteWorldStore.create(
                path,
                world_id=_WORLD,
                scenario="mine",
                scenario_hash="mine",
                design=design,
                random=SeedableRandomSource(0),
            )
            OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        else:
            store = SqliteWorldStore.open(path, scenario_hash="mine", design=design, random=SeedableRandomSource(0))
        self.store = store
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(store, distributor)
        exit = ObservationExit(_WORLD, half_hour_ticks_from_midnight(), clock_wording(), _Nobody())
        self.deliver_perception = DeliverPerception(self.scope, exit, PerceptionReportsReceived())
        distributor.register_receiver(DeliverPerceptionOfCommittedEvents(self.scope, design, self.deliver_perception))
        if create:
            self.scope.run(self._gen_to_the_tunnel)

    def _gen_to_the_tunnel(self, session: WorldSession) -> None:
        session.people_register().name(_GEN, DisplayName("ゲン"))
        session.aggregates().whereabouts().teleport(PersonBody(_GEN), self.design.nouns.spot_of(_TUNNEL), WorldTick(0))

    def gen_strikes_a_beast(self) -> None:
        attempt = AttackMonsterAttempt(_GEN, MonsterId("tunnel_beasts_1"), DisplayName("坑道の獣 (1)"))
        AttackMonster(CarryOutAction(self.scope, self.design))(AttackMonsterCommand(attempt))

    def gen_speaks(self) -> None:
        attempt = SpeechAttempt(_GEN, OrdinaryVoice(), SpeechContent("誰かいるか"))
        Speak(CarryOutAction(self.scope, self.design))(SpeakCommand(attempt))

    def pass_time(self) -> None:
        AcceptWorldTimePassage(self.scope, self.design)(AcceptWorldTimePassageCommand())

    def heard_at(self, spot: SpotId, from_level: SoundLevel = SoundLevel(0)) -> tuple[HeardSound, ...]:
        return self.scope.run(
            lambda session: (
                session.aggregates().sounds_heard_by_monsters().heard_at(spot, from_level, MonsterId("tunnel_beasts_1"))
            )
        )

    def level_people_hear_at(self, spot: SpotId, origin: SpotId, loudness: Loudness) -> object:
        return self.scope.run(
            lambda session: WorldPerceptionSenses(session.facts()).reach_of(origin, loudness).level_at(spot)
        )

    def loud(self) -> SoundLevel:
        return self.scope.run(lambda session: session.facts().rules().hearing.level_of(Loudness.LOUD))


class _Nobody:
    def receive(self, person: object, observation: object) -> None:
        pass


def test_blow_is_noted_with_the_reach_people_hear(design: WorldDesign, tmp_path: Path) -> None:
    """ゲンが北の坑道で獣を打つと (loud の音)、帳簿の音は北の坑道で鳴り、隣の坑夫の詰所には人に届けたのと同じ大きさで届いている。"""
    mine = _Mine(design, tmp_path / "world.sqlite")

    mine.gen_strikes_a_beast()

    heard = mine.heard_at(_REST)
    assert [sound.origin for sound in heard] == [_TUNNEL]
    assert heard[0].level == mine.level_people_hear_at(_REST, _TUNNEL, Loudness.LOUD)
    assert mine.heard_at(_TUNNEL, mine.loud()) != ()


def _loud_sound(origin: SpotId, kind: StimulusKindInDeliveryOrder) -> SoundStimulus:
    text = TextWithUnassignedPeople("音がした").about({})
    return SoundStimulus(
        origin=origin,
        loudness=Loudness.LOUD,
        clear=text,
        muffled=text,
        noticed_later=NotNoticedLater(),
        source=Noise(),
        involved=(),
        salience=Notable(),
        kind=kind,
        at=WorldTick(0),
    )


@pytest.mark.parametrize("author_sound_first", [True, False])
def test_sounds_are_noted_in_the_order_people_are_told(
    design: WorldDesign, tmp_path: Path, author_sound_first: bool
) -> None:
    """詰所に人が転移で着いた音と、作者の出来事で坑道に鳴った音が 1 つのまとまりに並ぶと、どちらのイベントが先に出ても、帳簿には坑道の音、詰所の音の順に書く (獣は同じ大きさなら先に書かれた音へ向かう)。"""
    mine = _Mine(design, tmp_path / "world.sqlite")
    author = _loud_sound(_TUNNEL, StimulusKindInDeliveryOrder.ACT_OR_HAPPENING)
    arrival = _loud_sound(_REST, StimulusKindInDeliveryOrder.PERSON_TELEPORTED_IN)

    mine.deliver_perception(
        DeliverPerceptionCommand(
            cause=HappeningFiring(HappeningId("collapse")),
            stimuli=(author, arrival) if author_sound_first else (arrival, author),
        )
    )

    assert [sound.origin for sound in mine.heard_at(_REST)] == [_TUNNEL, _REST]


def test_passing_time_clears_the_noted_sounds(design: WorldDesign, tmp_path: Path) -> None:
    """tick 0 に打つ音を書いたあと時間が 1 つ進むと、その音は帳簿から消える。残るのは、その tick のうちに打たれた獣が襲い返した音 (tick 1) だけ。"""
    mine = _Mine(design, tmp_path / "world.sqlite")
    mine.gen_strikes_a_beast()

    mine.pass_time()

    assert {sound.at for sound in mine.heard_at(_TUNNEL)} == {WorldTick(1)}


def test_noted_sound_survives_closing_and_reopening_the_world_file(design: WorldDesign, tmp_path: Path) -> None:
    """打つ音を書いたあと world.sqlite を閉じて開き直しても、北の坑道で鳴った音が帳簿に残っている。"""
    path = tmp_path / "world.sqlite"
    mine = _Mine(design, path)
    mine.gen_strikes_a_beast()
    before = mine.heard_at(_TUNNEL)
    mine.store.close()

    reopened = _Mine(design, path, create=False)

    assert reopened.heard_at(_TUNNEL) == before != ()


def test_world_without_monsters_keeps_no_sound_row_and_still_passes_time(tmp_path: Path) -> None:
    """獣を外した廃坑の山村 v2 では、世界を開いても音の帳簿の行を作らず、ゲンが声を出しても時間を進めても行を求めて止まらない。"""
    path = tmp_path / "world.sqlite"
    design = mine_without_beasts(tmp_path / "scenarios")
    mine = _Mine(design, path)

    mine.gen_speaks()
    mine.pass_time()

    rows = connect_world_file(path).execute("SELECT COUNT(*) FROM world_state WHERE kind = 'sounds_this_tick'")
    assert rows.fetchone() == (0,)
