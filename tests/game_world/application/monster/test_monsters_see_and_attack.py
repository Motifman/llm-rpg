"""獣が同じ場所の人を見て襲い、倒れた人は襲わず、出ていく人を追い、深手で逃げることを、廃坑の山村 v2 に獣を足した世界で、時間を進める手順 (AcceptWorldTimePassage) を通して保証する。"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from ai_rpg_world.being.contract import Observation, TextWithPeople
from ai_rpg_world.being.contract.text_with_people import PersonPlaceholderValue, UnidentifiedPerson
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.action.attack_monster import AttackMonster, AttackMonsterCommand
from ai_rpg_world.game_world.application.action.carry_out_action import CarryOutAction
from ai_rpg_world.game_world.application.action.start_travel import StartTravel, StartTravelCommand
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.built_in_attempts import AttackMonsterAttempt, TravelAttempt
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.monster import Chasing, Fleeing, MonsterState, Resting, Searching
from ai_rpg_world.game_world.domain.person import StatusEffect, WorldHappening
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    DisplayName,
    MonsterId,
    PersonId,
    SpotId,
    StatusEffectType,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import MonsterBody, NotAtSpot, PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.mine_with_beasts import BEASTS, UNDERGROUND_TERRITORY, mine_with_beasts
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.unwatched_for_tests import UNWATCHED
from tests.game_world.support.world_design_for_tests import clock_wording, half_hour_ticks_from_midnight

_WORLD = WorldId("world")
_GEN, _SAYO = PersonId("gen"), PersonId("sayo")
_DEN, _REST = SpotId("north_tunnel"), SpotId("miners_rest")
_FIRST, _SECOND = MonsterId("tunnel_beasts_1"), MonsterId("tunnel_beasts_2")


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
    """坑道の獣 (1)・(2) が眠る北の坑道 (薄暗い) に、ゲンとサヨが立つ世界。"""

    def __init__(self, design: WorldDesign, path: Path) -> None:
        self.design = design
        store = SqliteWorldStore.create(
            path, world_id=_WORLD, scenario="mine", scenario_hash="mine", design=design, random=SeedableRandomSource(0)
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(store, distributor)
        self.observations = _Observations()
        exit = ObservationExit(_WORLD, half_hour_ticks_from_midnight(), clock_wording(), self.observations)
        distributor.register_receiver(
            DeliverPerceptionOfCommittedEvents(
                self.scope, design, DeliverPerception(self.scope, exit, PerceptionReportsReceived())
            )
        )
        self.scope.run(self._people_in_the_den)
        self.observations.by_person.clear()

    def _people_in_the_den(self, session: WorldSession) -> None:
        for person, name in ((_GEN, "ゲン"), (_SAYO, "サヨ")):
            session.people_register().name(person, DisplayName(name))
            session.aggregates().whereabouts().teleport(
                PersonBody(person), self.design.nouns.spot_of(_DEN), WorldTick(0)
            )

    def darken_the_den(self) -> None:
        def darken(session: WorldSession) -> None:
            den = self.design.nouns.spot_of(_DEN)
            atmospheres = session.aggregates().atmospheres()
            atmospheres.change(den, replace(atmospheres.atmosphere_of(den), lighting=Lighting.PITCH_DARK))

        self.scope.run(darken)

    def knock_down(self, person: PersonId) -> None:
        self.scope.run(
            lambda session: (
                session.aggregates()
                .vitals(person)
                .take_damage(Damage(100), WorldTick(0), WorldHappening(), happened=UNWATCHED)
            )
        )

    def weaken(self, person: PersonId, *, to: int) -> None:
        self.scope.run(
            lambda session: (
                session.aggregates()
                .vitals(person)
                .take_damage(
                    Damage(session.facts().vitals(person).hp().current - to),
                    WorldTick(0),
                    WorldHappening(),
                    happened=UNWATCHED,
                )
            )
        )
        self.observations.by_person.clear()

    def sicken(self, person: PersonId) -> None:
        bad_air = StatusEffect(self.design.nouns.status_effect_of(StatusEffectType("bad_air")), WorldTick(9))
        self.scope.run(lambda session: session.aggregates().vitals(person).add_status_effect(bad_air))

    def spot_of(self, person: PersonId) -> SpotId | NotAtSpot:
        return self.scope.read(lambda facts: facts.whereabouts().spot_of(PersonBody(person)))

    def set_off_to_the_rest(self, person: PersonId) -> None:
        attempt = TravelAttempt(person, self.design.nouns.spot_of(_REST))
        StartTravel(CarryOutAction(self.scope, self.design), self.design)(StartTravelCommand(attempt))

    def gen_strikes(self, monster: MonsterId) -> None:
        attempt = AttackMonsterAttempt(_GEN, monster, DisplayName("坑道の獣 (1)"))
        AttackMonster(CarryOutAction(self.scope, self.design))(AttackMonsterCommand(attempt))

    def pass_time(self, ticks: int = 1) -> None:
        for _ in range(ticks):
            AcceptWorldTimePassage(self.scope, self.design)(AcceptWorldTimePassageCommand())

    def hp_of(self, person: PersonId) -> int:
        return self.scope.run(lambda session: session.facts().vitals(person).hp().current)

    def state_of(self, monster: MonsterId) -> MonsterState:
        return self.scope.run(lambda session: session.facts().monster(monster).state())

    def is_travelling(self, monster: MonsterId) -> bool:
        return self.scope.run(lambda session: session.facts().whereabouts().travel_of(MonsterBody(monster))) is not None

    def heading_of(self, monster: MonsterId) -> SpotId:
        travel = self.scope.run(lambda session: session.facts().whereabouts().travel_of(MonsterBody(monster)))
        assert travel is not None
        return travel.route.destination


def test_two_beasts_take_fifteen_each_from_the_people_they_see_every_tick(design: WorldDesign, tmp_path: Path) -> None:
    """北の坑道に立つゲンとサヨを、夜目のある坑道の獣 2 匹が見て、毎 tick 1 匹 15 ずつ襲い、2 tick で 2 人の HP の減りの合計は 60 になる。"""
    mine = _Mine(design, tmp_path / "world.sqlite")

    mine.pass_time()
    after_one = 200 - mine.hp_of(_GEN) - mine.hp_of(_SAYO)
    mine.pass_time()

    assert after_one == 30
    assert 200 - mine.hp_of(_GEN) - mine.hp_of(_SAYO) == 60


def test_fallen_person_is_neither_chased_nor_attacked(design: WorldDesign, tmp_path: Path) -> None:
    """倒れたサヨの横でゲンが立っていると、獣は 2 匹ともゲンだけを追い、サヨの HP は 0 のまま、ゲンの HP が 30 減る。"""
    mine = _Mine(design, tmp_path / "world.sqlite")
    mine.knock_down(_SAYO)

    mine.pass_time()

    assert (mine.state_of(_FIRST), mine.state_of(_SECOND)) == (Chasing(_GEN), Chasing(_GEN))
    assert (mine.hp_of(_GEN), mine.hp_of(_SAYO)) == (70, 0)


def test_person_attacked_by_two_beasts_in_one_tick_is_told_both(design: WorldDesign, tmp_path: Path) -> None:
    """倒れたサヨの横で立つゲンが、同じ tick に 2 匹に襲われると、ゲンには「坑道の獣 (1)に襲われた。」と「坑道の獣 (2)に襲われた。」の両方が届く。"""
    mine = _Mine(design, tmp_path / "world.sqlite")
    mine.knock_down(_SAYO)

    mine.pass_time()

    told = mine.observations.texts_of(_GEN)
    assert "坑道の獣 (1)に襲われた。" in told
    assert "坑道の獣 (2)に襲われた。" in told


def test_beast_follows_the_one_it_saw_leave(design: WorldDesign, tmp_path: Path) -> None:
    """倒れたサヨのそばで、ゲンを追っていた獣は、ゲンが坑夫の詰所へ出ていくのを見て、詰所へ歩き出す。"""
    mine = _Mine(design, tmp_path / "world.sqlite")
    mine.knock_down(_SAYO)
    mine.pass_time()

    mine.set_off_to_the_rest(_GEN)
    mine.pass_time()

    assert mine.state_of(_FIRST) == Chasing(_GEN, following=_REST)
    assert mine.heading_of(_FIRST) == _REST


def test_beast_does_not_go_past_the_one_who_fell_on_the_way(tmp_path: Path) -> None:
    """北の坑道から 3 tick の道を詰所へ歩き出したゲンが、その tick に息苦しさで倒れて坑道に横たわると、追っていた獣は詰所へ歩き出さず、坑道でゲンを探す (#2687)。"""
    mine_with_beasts(tmp_path / "scenarios")
    scenario = tmp_path / "scenarios" / "mine_with_beasts.yaml"
    written = scenario.read_text(encoding="utf-8")
    assert written.count("ends: [north_tunnel, miners_rest], travel_ticks: 1") == 1
    scenario.write_text(
        written.replace(
            "ends: [north_tunnel, miners_rest], travel_ticks: 1", "ends: [north_tunnel, miners_rest], travel_ticks: 3"
        ),
        encoding="utf-8",
    )
    mine = _Mine(load_scenario(scenario).design, tmp_path / "world.sqlite")
    mine.knock_down(_SAYO)
    mine.pass_time()
    mine.weaken(_GEN, to=1)
    mine.sicken(_GEN)

    mine.set_off_to_the_rest(_GEN)
    chased = mine.state_of(_FIRST)
    mine.pass_time()

    assert chased == Chasing(_GEN)
    assert (mine.hp_of(_GEN), mine.spot_of(_GEN)) == (0, _DEN)
    assert mine.state_of(_FIRST) == Searching(spot=_DEN, since=WorldTick(2))
    assert not mine.is_travelling(_FIRST)


def test_beast_whose_territory_is_its_den_stops_at_the_edge_and_searches(tmp_path: Path) -> None:
    """縄張りが北の坑道だけの獣は、ゲンが坑夫の詰所へ出ていくのを見ても歩き出さず、次の tick に北の坑道でゲンを探す。"""
    den_only = BEASTS.replace(
        f"home: north_tunnel, territory: {UNDERGROUND_TERRITORY}", "home: north_tunnel, territory: [north_tunnel]"
    )
    mine = _Mine(mine_with_beasts(tmp_path / "scenarios", den_only), tmp_path / "world.sqlite")
    mine.knock_down(_SAYO)
    mine.pass_time()

    mine.set_off_to_the_rest(_GEN)
    mine.pass_time()
    walked_off = mine.is_travelling(_FIRST)
    mine.pass_time()

    assert walked_off is False
    assert mine.state_of(_FIRST) == Searching(spot=_DEN, since=WorldTick(3))


def test_badly_wounded_beast_turns_and_its_turn_is_seen(tmp_path: Path) -> None:
    """HP が 9 割を下回ると逃げる獣をゲンが打つと (60 → 50)、獣はゲンから逃げ、サヨに「坑道の獣 (1)が身を翻した。」が届く。"""
    design = mine_with_beasts(tmp_path / "scenarios", BEASTS.replace("flees_below: never", "flees_below: 0.9"))
    mine = _Mine(design, tmp_path / "world.sqlite")

    mine.gen_strikes(_FIRST)

    assert mine.state_of(_FIRST) == Fleeing(threat=_GEN, last_seen=WorldTick(0))
    assert "坑道の獣 (1)が身を翻した。" in mine.observations.texts_of(_SAYO)


def test_resting_beasts_stay_asleep_when_no_one_is_standing(design: WorldDesign, tmp_path: Path) -> None:
    """ゲンとサヨがともに倒れていると、獣は眠ったまま動かない。"""
    mine = _Mine(design, tmp_path / "world.sqlite")
    mine.knock_down(_GEN)
    mine.knock_down(_SAYO)

    mine.pass_time()

    assert (mine.state_of(_FIRST), mine.state_of(_SECOND)) == (Resting(), Resting())


@pytest.mark.parametrize(("sees_in_dark", "chases"), [(False, False), (True, True)])
def test_only_beasts_with_night_vision_see_people_in_pitch_dark(
    tmp_path: Path, sees_in_dark: bool, chases: bool
) -> None:
    """真っ暗にした北の坑道では、夜目の無い獣は立っているゲンとサヨを見ずに眠ったまま、夜目のある獣は見て追う。"""
    beasts = BEASTS.replace("sees_in_dark: true", f"sees_in_dark: {str(sees_in_dark).lower()}")
    mine = _Mine(mine_with_beasts(tmp_path / "scenarios", beasts), tmp_path / "world.sqlite")
    mine.darken_the_den()

    mine.pass_time()

    assert isinstance(mine.state_of(_FIRST), Chasing) is chases


def test_timid_beast_turns_away_from_someone_staying_in_its_den_every_five_ticks(tmp_path: Path) -> None:
    """臆病な坑道の獣のねぐらにゲンが立ち続けると (サヨは倒れている)、獣 (1) は逃げた先に gives_up_after (4) のあいだとどまってから戻るので、ゲンに「坑道の獣 (1)が身を翻した。」が届くのは tick 1・6・11 の 5 tick ごとになる。"""
    mine = _Mine(
        mine_with_beasts(tmp_path / "scenarios", BEASTS.replace("temperament: hostile", "temperament: timid")),
        tmp_path / "world.sqlite",
    )
    mine.knock_down(_SAYO)

    turned_at = []
    for tick in range(1, 13):
        mine.observations.by_person.clear()
        mine.pass_time()
        if "坑道の獣 (1)が身を翻した。" in mine.observations.texts_of(_GEN):
            turned_at.append(tick)

    assert turned_at == [1, 6, 11]


def test_one_beside_sees_the_attack_before_the_fall(design: WorldDesign, tmp_path: Path) -> None:
    """HP が 10 のサヨが獣に襲われて倒れると、そばのゲンには、獣がサヨに襲いかかった文のあとに「サヨが倒れ、動かなくなった。」が届く (#2547)。"""
    mine = _Mine(design, tmp_path / "world.sqlite")
    mine.weaken(_SAYO, to=10)

    mine.pass_time()

    told = mine.observations.texts_of(_GEN)
    attacked = [index for index, text in enumerate(told) if text.endswith("がサヨに襲いかかった。")]
    assert attacked
    assert told.index("サヨが倒れ、動かなくなった。") > attacked[0]
