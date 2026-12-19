"""本物の廃坑の山村 v2 (data/scenarios/mine_village_v2.yaml) の坑道の獣が、大きな音で寄ってきて襲い、2 人で打てば倒せ、地上には出てこないことを、時間を進める手順を通して保証する。"""

from __future__ import annotations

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
from ai_rpg_world.game_world.application.action.speak import Speak, SpeakCommand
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
from ai_rpg_world.game_world.domain.action.built_in_attempts import (
    AttackMonsterAttempt,
    SpeechAttempt,
    TravelAttempt,
)
from ai_rpg_world.game_world.domain.action.speech import Shout, SpeechContent
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.monster import Chasing, MonsterState, Resting, Searching
from ai_rpg_world.game_world.domain.objects_and_items.items_changing_place import ItemsChangingPlace
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    ItemSpecId,
    MonsterId,
    PersonId,
    SpotId,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import MonsterBody, NotAtSpot, PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.world_design_for_tests import clock_wording, half_hour_ticks_from_midnight

_MINE_VILLAGE_V2 = Path(__file__).parents[4] / "data" / "scenarios" / "mine_village_v2.yaml"
_WORLD = WorldId("world")
_GEN, _SAYO = PersonId("gen"), PersonId("sayo")
_SHAFT_BOTTOM, _SHAFT_HEAD, _NORTH_TUNNEL, _MINERS_REST = (
    SpotId("north_shaft_bottom"),
    SpotId("north_shaft_head"),
    SpotId("north_tunnel"),
    SpotId("miners_rest"),
)
_NORTH_BEAST = MonsterId("north_beast_1")


@pytest.fixture(scope="module")
def design() -> WorldDesign:
    return load_scenario(_MINE_VILLAGE_V2).design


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
    """ゲンとサヨが、北の坑道 (北の獣のねぐら) の隣の北の竪坑の底に立つ、本物の廃坑の山村 v2。"""

    def __init__(self, design: WorldDesign, path: Path, people: tuple[PersonId, ...]) -> None:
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
        self._people = people
        self.scope.run(self._people_at_the_shaft_bottom)
        self.observations.by_person.clear()

    def _people_at_the_shaft_bottom(self, session: WorldSession) -> None:
        for person, name in ((_GEN, "ゲン"), (_SAYO, "サヨ")):
            if person in self._people:
                session.people_register().name(person, DisplayName(name))
                session.aggregates().whereabouts().teleport(
                    PersonBody(person), self.design.nouns.spot_of(_SHAFT_BOTTOM), WorldTick(0)
                )

    def gen_holds_a_lit_lantern(self) -> None:
        # 竪坑の底は暗く、灯が無いと獣は「暗がりの何か」としか見えず、打ちかかる相手に並ばない (D2420-2)
        def light(session: WorldSession) -> None:
            world = session.aggregates()
            flame = world.bring_item_into_world(self.design.nouns.item_spec_of(ItemSpecId("lamp_flame")), WorldTick(0))
            world.inventory(_GEN).receive(flame, ItemSpecId("lamp_flame"), WorldTick(0))
            ItemsChangingPlace(world).hold(_GEN, flame)

        self.scope.run(light)

    def gen_shouts(self) -> None:
        attempt = SpeechAttempt(_GEN, Shout(), SpeechContent("誰かいるか"))
        Speak(CarryOutAction(self.scope, self.design))(SpeakCommand(attempt))

    def strikes(self, person: PersonId) -> None:
        attempt = AttackMonsterAttempt(person, _NORTH_BEAST, DisplayName("坑道の獣 (1)"))
        AttackMonster(CarryOutAction(self.scope, self.design))(AttackMonsterCommand(attempt))

    def gen_climbs_the_ladder(self) -> None:
        self.gen_travels_to(_SHAFT_HEAD)

    def gen_travels_to(self, spot: SpotId) -> None:
        attempt = TravelAttempt(_GEN, self.design.nouns.spot_of(spot))
        StartTravel(CarryOutAction(self.scope, self.design), self.design)(StartTravelCommand(attempt))

    def pass_time(self) -> None:
        AcceptWorldTimePassage(self.scope, self.design)(AcceptWorldTimePassageCommand())

    def hp_of(self, person: PersonId) -> int:
        return self.scope.run(lambda session: session.facts().vitals(person).hp().current)

    def beast_spot(self) -> SpotId | NotAtSpot:
        return self.scope.run(lambda session: session.facts().whereabouts().spot_of(MonsterBody(_NORTH_BEAST)))

    def beast_state(self) -> MonsterState:
        return self.scope.run(lambda session: session.facts().monster(_NORTH_BEAST).state())

    def beast_is_dead(self) -> bool:
        return self.scope.run(lambda session: session.facts().monster(_NORTH_BEAST).is_dead())


def test_shout_brings_the_north_beast_which_two_people_kill_in_three_ticks(design: WorldDesign, tmp_path: Path) -> None:
    """カンテラの灯を手に持つゲンが北の竪坑の底で叫ぶと、北の坑道の獣が寄ってきて 1 人に 15 ずつ襲う。ゲンとサヨが毎 tick 1 回ずつ打つと 3 tick で倒れ (60 = 10 × 2 人 × 3)、2 人が受けた痛手は合わせて 45 になる。"""
    mine = _Mine(design, tmp_path / "world.sqlite", (_GEN, _SAYO))
    mine.gen_holds_a_lit_lantern()
    mine.gen_shouts()
    mine.pass_time()
    mine.pass_time()
    arrived_and_attacked = 200 - mine.hp_of(_GEN) - mine.hp_of(_SAYO)

    for _ in range(3):
        mine.strikes(_GEN)
        mine.strikes(_SAYO)
        if not mine.beast_is_dead():
            mine.pass_time()

    assert (mine.beast_spot(), arrived_and_attacked) == (_SHAFT_BOTTOM, 15)
    assert mine.beast_is_dead()
    assert 200 - mine.hp_of(_GEN) - mine.hp_of(_SAYO) == 45


def test_gen_sees_the_beast_come_attack_and_fall(design: WorldDesign, tmp_path: Path) -> None:
    """カンテラの灯を持って叫び獣を呼んだゲンには、獣が北の坑道の方から現れた文、襲いかかった文 (ゲン自身かサヨ)、サヨが打ちかかった文、倒れた文が届く。"""
    mine = _Mine(design, tmp_path / "world.sqlite", (_GEN, _SAYO))
    mine.gen_holds_a_lit_lantern()
    mine.gen_shouts()
    mine.pass_time()
    mine.pass_time()
    for _ in range(3):
        mine.strikes(_GEN)
        mine.strikes(_SAYO)
        if not mine.beast_is_dead():
            mine.pass_time()

    told = mine.observations.texts_of(_GEN)
    assert "坑道の獣 (1)が「北の坑道」の方から現れた。" in told
    assert "坑道の獣 (1)に襲われた。" in told or "坑道の獣 (1)がサヨに襲いかかった。" in told
    assert "サヨが坑道の獣 (1)に打ちかかった。" in told
    assert "坑道の獣 (1)が地に崩れ落ち、動かなくなった。" in told


def test_beast_does_not_follow_up_the_ladder_and_goes_home(design: WorldDesign, tmp_path: Path) -> None:
    """北の竪坑の底で叫んで寄ってきた獣に襲われたゲンが梯子を上って地上 (北の竪坑口) へ出ると、獣は追う・探すあいだも梯子を上らず、竪坑の底で探して 4 tick であきらめ、北の坑道へ帰って眠る。そのあいだ一度も竪坑口にいない。"""
    mine = _Mine(design, tmp_path / "world.sqlite", (_GEN,))
    mine.gen_shouts()
    mine.pass_time()
    mine.pass_time()
    came_and_attacked = (mine.beast_spot(), mine.hp_of(_GEN) < 100)
    mine.gen_climbs_the_ladder()
    mine.pass_time()
    still_after_gen = isinstance(mine.beast_state(), (Chasing, Searching))

    where_the_beast_was = [mine.beast_spot()]
    for _ in range(10):
        mine.pass_time()
        where_the_beast_was.append(mine.beast_spot())

    assert (came_and_attacked, still_after_gen) == ((_SHAFT_BOTTOM, True), True)
    assert _SHAFT_HEAD not in where_the_beast_was
    assert (mine.beast_spot(), mine.beast_state()) == (_NORTH_TUNNEL, Resting())


def test_passing_through_the_den_wakes_the_beast_which_follows(design: WorldDesign, tmp_path: Path) -> None:
    """物音を立てずに北の竪坑の底から北の坑道 (ねぐら) へ入ったゲンは、着いたその tick に眠る獣に見られて 15 を受ける。すぐ坑夫の詰所へ抜けても、獣は追ってきて詰所で襲う。ねぐらは立ち止まらずに通り抜けられない (D2422)。"""
    mine = _Mine(design, tmp_path / "world.sqlite", (_GEN,))
    mine.gen_travels_to(_NORTH_TUNNEL)
    mine.pass_time()
    seen_on_arrival = (mine.beast_state(), mine.hp_of(_GEN))
    mine.gen_travels_to(_MINERS_REST)
    mine.pass_time()
    mine.pass_time()

    assert seen_on_arrival == (Chasing(prey=_GEN), 85)
    assert (mine.beast_spot(), mine.hp_of(_GEN)) == (_MINERS_REST, 70)
