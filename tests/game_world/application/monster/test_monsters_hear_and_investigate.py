"""獣が音の帳簿から聞いた音で調べに行き、あきらめてねぐらへ帰ることを、廃坑の山村 v2 に獣を足した世界で、時間を進める手順 (AcceptWorldTimePassage) を通して保証する。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.being.contract import Observation, TextWithPeople
from ai_rpg_world.being.contract.text_with_people import PersonPlaceholderValue, UnidentifiedPerson
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.action.carry_out_action import CarryOutAction
from ai_rpg_world.game_world.application.action.speak import Speak, SpeakCommand
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.describe_scene import DescribeScene, DescribeSceneCommand
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.built_in_attempts import SpeechAttempt
from ai_rpg_world.game_world.domain.action.speech import OrdinaryVoice, Shout, SpeechContent
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.monster import Investigating, MonsterState, Resting, Returning
from ai_rpg_world.game_world.domain.sound import SoundLevel
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    MonsterId,
    PassageId,
    PassageStateName,
    PersonId,
    SpotId,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import MonsterBody, NoRoute, NotAtSpot, PersonBody, Route
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.mine_with_beasts import BEASTS, UNDERGROUND, UNDERGROUND_TERRITORY, mine_with_beasts
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.world_design_for_tests import clock_wording, half_hour_ticks_from_midnight

_WORLD = WorldId("world")
_GEN, _SAYO = PersonId("gen"), PersonId("sayo")
_DEN, _REST, _SOUTH = SpotId("north_tunnel"), SpotId("miners_rest"), SpotId("south_tunnel")
_FIRST, _SECOND = MonsterId("tunnel_beasts_1"), MonsterId("tunnel_beasts_2")
_LANDING = MonsterId("landing_beast_1")


@pytest.fixture(scope="module")
def design(tmp_path_factory: pytest.TempPathFactory) -> WorldDesign:
    return mine_with_beasts(tmp_path_factory.mktemp("scenarios"))


def _plain(text: str | TextWithPeople) -> str:
    if not isinstance(text, TextWithPeople):
        return text
    return text.template.format(**{key: _name_for(person) for key, person in text.people.items()})


def _name_for(person: PersonPlaceholderValue) -> str:
    if isinstance(person, UnidentifiedPerson):
        return "誰か"
    return person.visible_name or person.appearance


class _Observations:
    def __init__(self) -> None:
        self.by_person: dict[PersonId, list[Observation]] = {}

    def receive(self, person: PersonId, observation: Observation) -> None:
        self.by_person.setdefault(person, []).append(observation)

    def texts_of(self, person: PersonId) -> list[str]:
        return [_plain(observation.body) for observation in self.by_person.get(person, [])]


class _Mine:
    """坑道の獣 (1)・(2) が北の坑道で眠り、ゲンが坑夫の詰所に、サヨが sayo_at (既定は獣から見えない北の竪坑の底) にいる世界。"""

    def __init__(
        self, design: WorldDesign, path: Path, *, create: bool = True, sayo_at: SpotId = SpotId("north_shaft_bottom")
    ) -> None:
        self._sayo_at = sayo_at
        self.design = design
        random = SeedableRandomSource(0)
        if create:
            self.store = SqliteWorldStore.create(
                path, world_id=_WORLD, scenario="mine", scenario_hash="mine", design=design, random=random
            )
            OpenWorld(self.store)(OpenWorldCommand(world_id=_WORLD, design=design))
        else:
            self.store = SqliteWorldStore.open(path, scenario_hash="mine", design=design, random=random)
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(self.store, distributor)
        self.observations = _Observations()
        exit = ObservationExit(_WORLD, half_hour_ticks_from_midnight(), clock_wording(), self.observations)
        distributor.register_receiver(
            DeliverPerceptionOfCommittedEvents(
                self.scope, design, DeliverPerception(self.scope, exit, PerceptionReportsReceived())
            )
        )
        if create:
            self.scope.run(self._people_in_place)

    def _people_in_place(self, session: WorldSession) -> None:
        for person, name, spot in ((_GEN, "ゲン", _REST), (_SAYO, "サヨ", self._sayo_at)):
            session.people_register().name(person, DisplayName(name))
            session.aggregates().whereabouts().teleport(
                PersonBody(person), self.design.nouns.spot_of(spot), WorldTick(0)
            )

    def gen_says(self, voice: OrdinaryVoice | Shout) -> None:
        attempt = SpeechAttempt(_GEN, voice, SpeechContent("誰かいるか"))
        Speak(CarryOutAction(self.scope, self.design))(SpeakCommand(attempt))

    def gen_walks_off(self) -> None:
        # 叫んだゲンが詰所に残ると、着いた獣に見つかって追われる。音で調べに行く動きだけを見るため、遠くへ移す
        self.scope.run(lambda session: _gen_to(session, self.design, SpotId("village_square")))

    def pass_time(self, ticks: int = 1) -> None:
        for _ in range(ticks):
            AcceptWorldTimePassage(self.scope, self.design)(AcceptWorldTimePassageCommand())

    def bar_the_fire_door(self) -> None:
        def bar(session: WorldSession) -> None:
            door = self.design.nouns.passage_of(PassageId("fire_door"))
            session.aggregates().passages().change_state(door, PassageStateName("barred"))

        self.scope.run(bar)

    def state_of(self, monster: MonsterId) -> MonsterState:
        return self.scope.run(lambda session: session.facts().monster(monster).state())

    def spot_of(self, monster: MonsterId) -> SpotId | NotAtSpot:
        return self.scope.run(lambda session: session.facts().whereabouts().spot_of(MonsterBody(monster)))

    def route_of(self, monster: MonsterId) -> Route:
        travel = self.scope.run(lambda session: session.facts().whereabouts().travel_of(MonsterBody(monster)))
        assert travel is not None
        return travel.route

    def monster_route(self, start: SpotId, destination: SpotId) -> Route | NoRoute:
        underground = frozenset(SpotId(spot) for spot in UNDERGROUND)
        return self.scope.run(
            lambda session: self.design.ways_for_monsters(session.facts()).route(start, destination, underground)
        )

    def scene_lines_of(self, person: PersonId) -> list[str]:
        here = DescribeScene(self.scope, self.design)(DescribeSceneCommand(person)).here
        assert here is not None
        return _plain(here.text).splitlines()


def test_beasts_wake_to_a_shout_next_door_and_set_off_toward_it(design: WorldDesign, tmp_path: Path) -> None:
    """坑夫の詰所でゲンが叫ぶ (very_loud) と、時間が進んだとき、隣の北の坑道で眠る獣は 2 匹とも詰所を調べに行く状態になり、詰所へ歩き出す。"""
    mine = _Mine(design, tmp_path / "world.sqlite")

    mine.gen_says(Shout())
    mine.pass_time()

    for beast in (_FIRST, _SECOND):
        assert mine.state_of(beast) == Investigating(spot=_REST, since=WorldTick(1))
        assert mine.route_of(beast).destination == _REST


def test_ordinary_voice_next_door_does_not_wake_the_beasts(design: WorldDesign, tmp_path: Path) -> None:
    """坑夫の詰所でゲンがふつうの声で話しても、北の坑道に届く大きさは loud に足りず、獣は眠ったままねぐらにいる。"""
    mine = _Mine(design, tmp_path / "world.sqlite")

    mine.gen_says(OrdinaryVoice())
    mine.pass_time()

    assert (mine.state_of(_FIRST), mine.spot_of(_FIRST)) == (Resting(), _DEN)


def test_beasts_give_up_after_four_ticks_and_go_back_to_sleep_at_home(design: WorldDesign, tmp_path: Path) -> None:
    """叫んだゲンが立ち去ったあと、詰所に着いた獣は、聞いてから 4 tick たつとねぐらへ帰りはじめ、次の tick に北の坑道へ着いて眠る。"""
    mine = _Mine(design, tmp_path / "world.sqlite")
    mine.gen_says(Shout())
    mine.gen_walks_off()
    mine.pass_time()

    mine.pass_time(3)
    still_there = (mine.state_of(_FIRST), mine.spot_of(_FIRST))
    mine.pass_time()
    giving_up = mine.state_of(_FIRST)
    mine.pass_time()

    assert still_there == (Investigating(spot=_REST, since=WorldTick(1)), _REST)
    assert giving_up == Returning()
    assert (mine.state_of(_FIRST), mine.spot_of(_FIRST)) == (Resting(), _DEN)


def test_beast_does_not_take_a_barred_door(design: WorldDesign, tmp_path: Path) -> None:
    """北の坑道から南の坑道への獣の道は、防火扉が開いていれば扉 1 枚を抜け、閂が掛かっていれば扉を通らない。"""
    mine = _Mine(design, tmp_path / "world.sqlite")
    opened = mine.monster_route(_DEN, _SOUTH)
    mine.bar_the_fire_door()
    barred = mine.monster_route(_DEN, _SOUTH)

    assert isinstance(opened, Route) and [passage.passage_id for passage in opened.passages] == [PassageId("fire_door")]
    assert isinstance(barred, Route)
    assert PassageId("fire_door") not in {passage.passage_id for passage in barred.passages}


def test_beasts_go_through_the_open_fire_door_to_a_shout(design: WorldDesign, tmp_path: Path) -> None:
    """防火扉が開いていれば、南の坑道の叫び声は北の坑道に loud で届き、獣は扉を抜けて南の坑道へ向かう。"""
    mine = _Mine(design, tmp_path / "world.sqlite")
    mine.scope.run(lambda session: _gen_to(session, mine.design, _SOUTH))

    mine.gen_says(Shout())
    mine.pass_time()

    assert [passage.passage_id for passage in mine.route_of(_FIRST).passages] == [PassageId("fire_door")]


def _gen_to(session: WorldSession, design: WorldDesign, spot: SpotId) -> None:
    session.aggregates().whereabouts().teleport(PersonBody(_GEN), design.nouns.spot_of(spot), WorldTick(0))


def test_shout_before_closing_the_world_file_still_wakes_the_beasts(design: WorldDesign, tmp_path: Path) -> None:
    """ゲンが叫んだあと、時間を進める前に world.sqlite を閉じて開き直しても、次に時間が進むと獣は詰所を調べに行く。"""
    path = tmp_path / "world.sqlite"
    mine = _Mine(design, path)
    mine.gen_says(Shout())
    mine.store.close()

    reopened = _Mine(design, path, create=False)
    reopened.pass_time()

    assert reopened.state_of(_FIRST) == Investigating(spot=_REST, since=WorldTick(1))


def test_footsteps_after_time_passes_are_heard_on_the_next_tick(design: WorldDesign, tmp_path: Path) -> None:
    """獣が歩き出した足音は、時間が進む確定のあとに帳簿へ書かれ、空にされずに次の tick まで北の坑道の音として残る。"""
    mine = _Mine(design, tmp_path / "world.sqlite")
    mine.gen_says(Shout())

    mine.pass_time()

    heard = mine.scope.run(
        lambda session: session.aggregates().sounds_heard_by_monsters().heard_at(_DEN, SoundLevel(0), _LANDING)
    )
    assert _DEN in {sound.origin for sound in heard}


def test_people_see_the_beasts_leave_and_arrive(tmp_path: Path) -> None:
    """打たれるまで人を追わない獣 (Retaliating) のとき、叫んだあと、北の坑道のサヨには獣が 2 匹とも詰所の方へ去るのが見え、次の tick に暗い詰所のゲンには何か大きなものが近づくのが形だけ見え、場面には暗がりに何かがいる。"""
    design = mine_with_beasts(tmp_path / "scenarios", beasts=_RETALIATING_BEASTS)
    mine = _Mine(design, tmp_path / "world.sqlite", sayo_at=_DEN)
    mine.gen_says(Shout())
    mine.observations.by_person.clear()

    mine.pass_time()
    sayo_saw = mine.observations.texts_of(_SAYO)
    mine.pass_time()

    assert sayo_saw == [
        "坑道の獣 (1)が「坑夫の詰所」の方へ去っていった。",
        "坑道の獣 (2)が「坑夫の詰所」の方へ去っていった。",
    ]
    assert mine.observations.texts_of(_GEN)[-2:] == [
        "暗がりから、何か大きなものが近づいてきた。",
        "暗がりから、何か大きなものが近づいてきた。",
    ]
    assert mine.scene_lines_of(_GEN).count("  - 暗がりに何かがいる") == 2


_RETALIATING_BEASTS = BEASTS.replace("temperament: hostile", "temperament: retaliating")

_WHISPER_HEARING_BEAST = """
monster_kinds:
  mine_beast:
    name: 坑道の獣
    description: 坑道の闇に棲みついた、熊ほどの大きさの獣。
    max_hp: 60
    attack: { damage: 15, every: 1 }
    senses: { sees_in_dark: true, hears_from: whisper }
    temperament: hostile
    flees_below: never
    gives_up_after: 4
    wander_chance: 0
monster_spawns:
  tunnel_beasts: { kind: mine_beast, count: 1, home: north_tunnel, territory: UNDERGROUND }
""".replace("UNDERGROUND", UNDERGROUND_TERRITORY)


def test_beast_hearing_whispers_does_not_turn_back_on_its_own_footsteps(tmp_path: Path) -> None:
    """囁きまで聞く獣が叫び声で北の坑道から詰所へ歩くと、詰所に着いた tick に北の坑道に残した自分の足音を聞いても戻らず、詰所を調べ続ける。"""
    design = mine_with_beasts(tmp_path / "scenarios", beasts=_WHISPER_HEARING_BEAST)
    mine = _Mine(design, tmp_path / "world.sqlite")
    mine.gen_says(Shout())
    mine.gen_walks_off()
    mine.pass_time()

    mine.pass_time()

    assert (mine.state_of(_FIRST), mine.spot_of(_FIRST)) == (Investigating(spot=_REST, since=WorldTick(1)), _REST)
