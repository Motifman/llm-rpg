from __future__ import annotations

from ai_rpg_world.being.contract import Observation, ObservedTime, SeenOrHeard, TextWithPeople
from ai_rpg_world.eventing import new_event_stamp
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_surroundings import DeliverSurroundings, DeliverSurroundingsCommand
from ai_rpg_world.game_world.application.look_around import LookAround
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.perception.handlers.deliver_surroundings_on_arrival_handler import (
    DeliverSurroundingsOnArrivalHandler,
)
from ai_rpg_world.game_world.domain.person.life_state import WorldHappening
from ai_rpg_world.game_world.domain.value_object import Damage, MonsterId, PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import MonsterBody, OccupantEnteredSpotEvent, PersonBody
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.death_for_tests import die_with_the_world_caught_up
from tests.game_world.support.monster_declarations_for_tests import monster_spawn, monster_spec
from tests.game_world.support.unwatched_for_tests import UNWATCHED
from tests.game_world.support.world_design_for_tests import (
    character,
    clock_wording,
    compose_world,
    half_hour_ticks_from_midnight,
    nouns,
    passage,
    spot,
)

_WORLD = WorldId("deliver_surroundings_world")
_ALICE, _BOB, _CAROL, _DAVE = (PersonId(name) for name in ("alice", "bob", "carol", "dave"))
_AT = WorldTick(3)


class _ObservationsReceived:
    def __init__(self) -> None:
        self.by_person: dict[PersonId, list[Observation]] = {}

    def receive(self, person: PersonId, observation: Observation) -> None:
        self.by_person.setdefault(person, []).append(observation)


class _World:
    """明るい洞窟に alice・bob・carol、小屋に dave だけがいる。洞窟と小屋が道でつながる。"""

    def __init__(self, beasts_in_the_cave: int = 0) -> None:
        bears = (monster_spawn("bear", "cave", count=beasts_in_the_cave),) if beasts_in_the_cave else ()
        design = compose_world(
            nouns(
                monster_specs=[monster_spec()],
                monster_spawns=bears,
                spots=[spot("cave"), spot("hut")],
                passages=[passage("cave_hut", ("cave", "hut"))],
                characters=[
                    character("alice", "cave"),
                    character("bob", "cave"),
                    character("carol", "cave"),
                    character("dave", "hut"),
                ],
            )
        )
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="deliver_surroundings_world",
            scenario_hash="deliver_surroundings_world",
            design=design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        self._scope = CommandScope(store, CommittedEventsDistributor())
        self.received = _ObservationsReceived()
        self._cave = design.nouns.spot_of(SpotId("cave"))
        self.deliver = DeliverSurroundings(
            LookAround(self._scope, design),
            design,
            ObservationExit(_WORLD, half_hour_ticks_from_midnight(), clock_wording(), self.received),
        )

    def delivers_surroundings_to(self, person: PersonId) -> None:
        self.deliver(DeliverSurroundingsCommand(person=person, at=_AT))

    def beasts_in_the_cave(self) -> int:
        return self._scope.run(
            lambda session: sum(
                isinstance(occupant, MonsterBody)
                for occupant in session.facts().whereabouts().sections_of_occupants_at(self._cave)
            )
        )

    def falls(self, person: PersonId) -> None:
        self._scope.run(
            lambda session: (
                session.aggregates().vitals(person).take_damage(Damage(999), _AT, WorldHappening(), happened=UNWATCHED)
            )
        )

    def dies(self, person: PersonId) -> None:
        self._scope.run(lambda session: die_with_the_world_caught_up(session, person))


class TestDeliverSurroundings:
    """DeliverSurroundings が、見渡した場面の人と倒れた体を 1 つの観測にして本人へ渡すことを保証する。

    人も倒れた体もいなければ観測を出さない。いる側の文だけを、人、倒れた体の順につなぐ。
    """

    def test_people_and_bodies_arrive_as_one_seen_observation(self) -> None:
        """洞窟の alice には、bob の文に倒れた carol の文が続く観測が 1 つだけ、見聞きした経路と渡した時刻で届く。"""
        world = _World()
        world.falls(_CAROL)

        world.delivers_surroundings_to(_ALICE)

        [observation] = world.received.by_person[_ALICE]
        assert isinstance(observation.body, TextWithPeople)
        assert observation.body.template == "ここには{person_1}がいる。{person_2}が倒れている。"
        assert (observation.route, observation.time) == (SeenOrHeard(), ObservedTime(display="Day 1 深夜 1:30"))
        assert set(world.received.by_person) == {_ALICE}

    def test_the_dead_arrive_apart_from_the_fallen(self) -> None:
        """倒れている bob と死んだ carol がいる洞窟の alice には、「倒れている」の文に「倒れたまま、息をしていない」の文が続く観測が届く。"""
        world = _World()
        world.falls(_BOB)
        world.dies(_CAROL)

        world.delivers_surroundings_to(_ALICE)

        [observation] = world.received.by_person[_ALICE]
        assert isinstance(observation.body, TextWithPeople)
        assert observation.body.template == "{person_1}が倒れている。{person_2}が倒れたまま、息をしていない。"

    def test_beasts_in_the_cave_are_left_out_of_the_look_around(self) -> None:
        """獣 2 匹もいる洞窟で alice に渡す見渡しの観測は、獣のいない洞窟と同じ文で、出てくるのは bob と carol だけになる。獣は毎ターンの場面にだけ出す (D2420)。"""
        with_beasts, without_beasts = _World(beasts_in_the_cave=2), _World()
        assert with_beasts.beasts_in_the_cave() == 2

        with_beasts.delivers_surroundings_to(_ALICE)
        without_beasts.delivers_surroundings_to(_ALICE)

        [seen_with_beasts] = with_beasts.received.by_person[_ALICE]
        [seen_without_beasts] = without_beasts.received.by_person[_ALICE]
        assert isinstance(seen_with_beasts.body, TextWithPeople)
        assert isinstance(seen_without_beasts.body, TextWithPeople)
        assert (
            seen_with_beasts.body.template,
            sorted(person.appearance for person in seen_with_beasts.body.people.values()),
        ) == (
            seen_without_beasts.body.template,
            sorted(person.appearance for person in seen_without_beasts.body.people.values()),
        )

    def test_no_observation_when_no_one_else_is_there(self) -> None:
        """小屋に 1 人きりの dave には、観測が届かない。"""
        world = _World()

        world.delivers_surroundings_to(_DAVE)

        assert world.received.by_person == {}

    def test_no_observation_for_a_fallen_person(self) -> None:
        """倒れている carol には場面が無く、観測が届かない。"""
        world = _World()
        world.falls(_CAROL)

        world.delivers_surroundings_to(_CAROL)

        assert world.received.by_person == {}


class TestDeliverSurroundingsOnArrivalHandler:
    """DeliverSurroundingsOnArrivalHandler が、場所に着いた本人にだけ、着いた時刻で場面を渡すことを保証する。"""

    def test_only_the_arriving_person_gets_the_surroundings(self) -> None:
        """bob が小屋から洞窟に着くと、bob に着いた時刻の場面が届き、洞窟に元からいた alice と carol には届かない。"""
        world = _World()
        arrived = OccupantEnteredSpotEvent(
            **new_event_stamp(),
            world_id=_WORLD,
            occupant=PersonBody(_BOB),
            spot=SpotId("cave"),
            origin=SpotId("hut"),
            at=WorldTick(5),
        )

        DeliverSurroundingsOnArrivalHandler(world.deliver).handle(arrived)

        assert set(world.received.by_person) == {_BOB}
        assert [observation.time for observation in world.received.by_person[_BOB]] == [
            ObservedTime(display="Day 1 深夜 2:30")
        ]

    def test_arriving_monster_brings_no_surroundings_to_anyone(self) -> None:
        """獣 (MonsterBody) が洞窟に着いても、洞窟にいる alice・bob・carol を含め、誰にも場面は届かない。"""
        world = _World()
        arrived = OccupantEnteredSpotEvent(
            **new_event_stamp(),
            world_id=_WORLD,
            occupant=MonsterBody(MonsterId("bear_1")),
            spot=SpotId("cave"),
            origin=SpotId("hut"),
            at=WorldTick(5),
        )

        DeliverSurroundingsOnArrivalHandler(world.deliver).handle(arrived)

        assert world.received.by_person == {}
