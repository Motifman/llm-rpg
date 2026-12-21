from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import TypeVar, final

import pytest

from ai_rpg_world.being.contract import Observation, TextWithPeople
from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
    WorldTimePassed,
)
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.character import CharacterDeclaration
from ai_rpg_world.game_world.domain.declaration.no_announcement import NoAnnouncement
from ai_rpg_world.game_world.domain.declaration.object_and_item import ItemSpecDeclaration
from ai_rpg_world.game_world.domain.declaration.progress import OutcomeDeclaration
from ai_rpg_world.game_world.domain.declaration.spot import PassageDeclaration
from ai_rpg_world.game_world.domain.declaration.time_and_weather import (
    ChangesEvery,
    DayNightDeclaration,
    DayPhaseDeclaration,
    DayPhaseName,
    NoChange,
    NoDayNight,
    NoWeather,
    TimeOfDay,
    WeatherDeclaration,
    WeatherState,
)
from ai_rpg_world.game_world.domain.declaration.time_and_weather.everyone_awake import EveryoneAwake
from ai_rpg_world.game_world.domain.declaration.time_and_weather.weather_type import WeatherType
from ai_rpg_world.game_world.domain.declaration.verb.ending_declaration import NoEnding
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.exception.world_contents_exception import AggregateNotInWorldException
from ai_rpg_world.game_world.domain.objects_and_items import ItemGivenUpEvent, ItemRanOutEvent
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.objects_and_items.where_item_was import CarriedBy, LyingAt
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.person.life_state import Alive, Down, LifeState, WorldHappening
from ai_rpg_world.game_world.domain.person.person_outcomes import DeclaredOutcome, Died, PersonOutcomeDecidedEvent
from ai_rpg_world.game_world.domain.person.person_vitals_events import (
    HungerLevelChangedEvent,
    PersonDamagedEvent,
    PersonDiedEvent,
)
from ai_rpg_world.game_world.domain.rules.death_rule import DeathRule
from ai_rpg_world.game_world.domain.rules.world_rules import WorldRules
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    DisplayName,
    FatigueAmount,
    HungerAmount,
    OutcomeId,
    PersonId,
    SpotId,
    Ticks,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import (
    AtSpot,
    DepartedPerson,
    Location,
    OccupantEnteredSpotEvent,
    OccupantPlacedEvent,
    OpenArea,
    PersonBody,
    Route,
    TravelBlockedEvent,
)
from ai_rpg_world.game_world.domain.world_progress import VoteFor
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.domain.whereabouts._builders import CLOSED, door
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.unwatched_for_tests import UNWATCHED
from tests.game_world.support.verb_declarations_for_tests import everyone_votes_on
from tests.game_world.support.world_design_for_tests import (
    CLEAR_TURNS_CLOUDY_ONE_IN_FOUR,
    character,
    clock_wording,
    compose_world,
    group_decision,
    item_spec,
    lasting,
    nouns,
    passage,
    spot,
)
from tests.game_world.support.world_in_memory import FractionsInOrder
from tests.game_world.support.world_rules_for_tests import world_rules_for_tests

_WORLD = WorldId("world")
_HARU = PersonId("haru")
_PLAZA = SpotId("plaza")
_MINE = SpotId("mine")
_LAMP = replace(item_spec("lamp"), lasts=lasting(5, "ランプの油が切れた"))
_ROPE = item_spec("rope")
_AKI = PersonId("aki")
_NATSU = PersonId("natsu")
_RESCUED = OutcomeDeclaration(
    outcome_id=OutcomeId("rescued"),
    announcement=TextWithUnassignedPeople("{each_person}は昇降機で外へ出た。"),
)
_EXILE = group_decision("exile")
_Read = TypeVar("_Read")
_Event = TypeVar("_Event", bound=DomainEvent)


class _World:
    def __init__(
        self,
        *,
        characters: tuple[CharacterDeclaration, ...] = (),
        passages: tuple[PassageDeclaration, ...] = (),
        item_specs: tuple[ItemSpecDeclaration, ...] = (),
        rules: WorldRules | None = None,
        weather: WeatherDeclaration | NoWeather = NoWeather(),
        day_night: DayNightDeclaration | NoDayNight = NoDayNight(),
        fractions: tuple[float, ...] = (),
    ) -> None:
        design: WorldDesign = compose_world(
            nouns(
                spots=(spot("plaza"), spot("mine")),
                passages=passages,
                item_specs=item_specs,
                characters=characters,
                outcomes=(_RESCUED,),
                group_decisions=(_EXILE,),
            ),
            group_decision_rules=(everyone_votes_on(_EXILE),),
            world_rules=rules,
            weather=weather,
            day_night=day_night,
            ending=NoEnding(),
        )
        self.design = design
        self.store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="scenario",
            scenario_hash="hash",
            design=design,
            random=FractionsInOrder(fractions),
        )
        OpenWorld(self.store)(OpenWorldCommand(world_id=_WORLD, design=design))
        self.events: list[DomainEvent] = []
        self.distributor = CommittedEventsDistributor()
        self.distributor.register_receiver(self)
        self.scope = CommandScope(self.store, self.distributor)

    def leave_by_rescue(self, person: PersonId) -> None:
        def leave(session: WorldSession) -> None:
            session.aggregates().outcomes().decide(person, DeclaredOutcome(_RESCUED), session.facts().now())
            session.aggregates().whereabouts().remove(PersonBody(person))

        self.scope.run(leave)

    def knock_down(self, person: PersonId) -> None:
        self.scope.run(
            lambda session: (
                session.aggregates()
                .vitals(person)
                .take_damage(Damage(9999), session.facts().now(), WorldHappening(), happened=UNWATCHED)
            )
        )

    def vitals_of(self, person: PersonId) -> tuple[LifeState, HungerAmount]:
        return self.read(
            lambda session: (session.facts().vitals(person).life_state(), session.facts().vitals(person).hunger())
        )

    def tire(self, person: PersonId) -> None:
        self.scope.run(lambda session: session.aggregates().vitals(person).exert(session.facts().rules().fatigue))

    def fatigue_of(self, person: PersonId) -> FatigueAmount:
        return self.read(lambda session: session.facts().vitals(person).fatigue())

    def receive(self, events: tuple[DomainEvent, ...]) -> None:
        self.events.extend(events)

    def pass_ticks(self, ticks: int) -> None:
        for _ in range(ticks):
            assert isinstance(
                AcceptWorldTimePassage(self.scope, self.design)(AcceptWorldTimePassageCommand()), WorldTimePassed
            )

    def read(self, reading: Callable[[WorldSession], _Read]) -> _Read:
        session = self.store.session()
        try:
            return reading(session)
        finally:
            session.roll_back()

    def carried_by_haru(self) -> tuple[ItemInstanceId, ...]:
        return self.read(lambda session: session.facts().inventory(_HARU).items())

    def events_of(self, kind: type[_Event]) -> list[_Event]:
        return [event for event in self.events if isinstance(event, kind)]


def _haru_carrying(*specs: ItemSpecDeclaration) -> CharacterDeclaration:
    return replace(character("haru", "plaza"), initial_items=tuple(spec.item_spec_id for spec in specs))


def _weather(changes: NoChange | ChangesEvery) -> WeatherDeclaration:
    return WeatherDeclaration(initial=WeatherType.CLEAR, changes=changes, obscuring=frozenset())


def _weather_now(world: _World) -> WeatherState:
    def current(session: WorldSession) -> WeatherState:
        weather = session.facts().weather()
        assert not isinstance(weather, NoWeather)
        return weather.current()

    return world.read(current)


def _haru_location(world: _World) -> Location:
    return world.read(lambda session: session.facts().whereabouts().location_of(PersonBody(_HARU)))


def _tiring_rules() -> WorldRules:
    base = world_rules_for_tests()
    return replace(
        base,
        fatigue=replace(base.fatigue, per_exertion=FatigueAmount(10), recovery_per_tick=FatigueAmount(3)),
    )


def _now(session: WorldSession) -> WorldTick:
    return session.facts().now()


class TestAcceptWorldTimePassageClock:
    """AcceptWorldTimePassage が、1 回で世界の時計を 1 tick 進めることを保証する。"""

    def test_one_pass_advances_the_clock_by_one_tick(self) -> None:
        """時刻 0 の世界で 1 回呼ぶと、時刻は 1 になる。"""
        world = _World()

        world.pass_ticks(1)

        assert world.read(_now) == WorldTick(1)


class TestAcceptWorldTimePassageTravels:
    """AcceptWorldTimePassage が、移動中の人を Whereabouts.advance_travels のとおりに進めることを保証する。"""

    def test_traveller_arrives_after_the_ticks_of_the_passage(self) -> None:
        """広場から坑道まで 2 tick かかる通路を歩き出した人は、2 tick 進めると坑道に着く。"""
        road = passage("road", ("plaza", "mine"), travel_ticks=2)
        world = _World(characters=(character("haru", "plaza"),), passages=(road,))
        world.scope.run(
            lambda session: session.aggregates().whereabouts().start_travel(PersonBody(_HARU), Route(_PLAZA, (road,)))
        )

        world.pass_ticks(2)

        assert _haru_location(world) == AtSpot(_MINE, OpenArea())

    def test_arrival_is_stamped_with_the_tick_after_the_clock_advanced(self) -> None:
        """1 tick の通路を歩き出した人が 1 回目で着くと、OccupantEnteredSpotEvent の at は時計を進めた後の 1 になる。"""
        road = passage("road", ("plaza", "mine"), travel_ticks=1)
        world = _World(characters=(character("haru", "plaza"),), passages=(road,))
        world.scope.run(
            lambda session: session.aggregates().whereabouts().start_travel(PersonBody(_HARU), Route(_PLAZA, (road,)))
        )

        world.pass_ticks(1)

        entered = world.events_of(OccupantEnteredSpotEvent)
        assert [(event.spot, event.at) for event in entered] == [(_MINE, WorldTick(1))]

    def test_traveller_on_a_closed_passage_is_stopped_where_they_departed(self) -> None:
        """歩いている途中で通路が閉じると、時間を進めたときに出発した場所へ戻され、TravelBlockedEvent が出る。"""
        gate = door("gate", "plaza", "mine", initial=CLOSED, ticks=3)
        world = _World(characters=(character("haru", "plaza"),), passages=(gate,))
        world.scope.run(
            lambda session: session.aggregates().whereabouts().start_travel(PersonBody(_HARU), Route(_PLAZA, (gate,)))
        )

        world.pass_ticks(1)

        assert _haru_location(world) == AtSpot(_PLAZA, OpenArea())
        assert len(world.events_of(TravelBlockedEvent)) == 1


class TestAcceptWorldTimePassageVitals:
    """AcceptWorldTimePassage が、全員の体の時間を、時計が進んだあとの時刻で進めることを保証する。"""

    def test_starving_person_dies_once_the_grace_after_falling_has_passed(self) -> None:
        """空腹の限界 1 で飢えると倒れる世界で、倒れてから 1 tick の猶予を過ぎる 2 tick 目に死に、PersonDiedEvent が出る。"""
        base = world_rules_for_tests()
        rules = replace(
            base,
            hunger=replace(
                base.hunger, per_tick=HungerAmount(1), limit=HungerAmount(1), starvation_damage=Damage(9999)
            ),
            death=DeathRule(grace=Ticks(1)),
        )
        world = _World(characters=(character("haru", "plaza"),), rules=rules)

        world.pass_ticks(2)

        died = world.events_of(PersonDiedEvent)
        assert [(event.person, event.died_at) for event in died] == [(_HARU, WorldTick(2))]

    def test_person_staying_put_recovers_the_declared_amount_every_tick(self) -> None:
        """体を 1 回使って疲れが 10 になった人は、1 tick に 3 取れる世界で 2 tick 過ごすと、疲れが 4 になる。"""
        world = _World(characters=(character("haru", "plaza"),), rules=_tiring_rules())
        world.tire(_HARU)

        world.pass_ticks(2)

        assert world.fatigue_of(_HARU) == FatigueAmount(4)

    @pytest.mark.parametrize(
        ("gate", "ends_at"),
        [
            (passage("road", ("plaza", "mine"), travel_ticks=1), "mine"),
            (door("gate", "plaza", "mine", initial=CLOSED, ticks=3), "plaza"),
        ],
        ids=["arrives", "turned_back"],
    )
    def test_person_on_the_way_recovers_only_from_the_tick_after_travelling_ends(
        self, gate: PassageDeclaration, ends_at: str
    ) -> None:
        """移動していた tick は、着いた tick も、閉じた扉で戻された tick も疲れが取れず、次の tick から取れる。"""
        world = _World(characters=(character("haru", "plaza"),), passages=(gate,), rules=_tiring_rules())
        world.tire(_HARU)
        world.scope.run(
            lambda session: session.aggregates().whereabouts().start_travel(PersonBody(_HARU), Route(_PLAZA, (gate,)))
        )

        world.pass_ticks(1)
        at_the_end_of_travel = (_haru_location(world), world.fatigue_of(_HARU))
        world.pass_ticks(1)

        assert at_the_end_of_travel == (AtSpot(SpotId(ends_at), OpenArea()), FatigueAmount(10))
        assert world.fatigue_of(_HARU) == FatigueAmount(7)

    def test_person_who_dies_has_death_as_outcome_without_any_handler(self) -> None:
        """死の反応のハンドラを 1 つも配線しなくても、ハルが飢えて死んだ 2 tick 目の時間の経過で、ハルの結末は Died に決まり、2 tick 目の PersonOutcomeDecidedEvent が出る。"""
        world = _World(characters=(character("haru", "plaza"),), rules=_starving_rules())

        world.pass_ticks(2)

        assert world.read(lambda session: session.facts().outcomes().outcome_of(_HARU)) == Died()
        decided = world.events_of(PersonOutcomeDecidedEvent)
        assert [(event.person, event.outcome, event.at) for event in decided] == [(_HARU, Died(), WorldTick(2))]

    def test_person_who_dies_leaves_the_choices_of_an_open_vote_without_any_handler(self) -> None:
        """3 人が飢えて倒れた 1 tick 目のあとに開いた投票でアキがハルに入れると、ハンドラを 1 つも配線しなくても、3 人が死ぬ 2 tick 目の時間の経過で、アキの票は戻り、ハルは選ばれる人から外れる。"""
        world = _World(
            characters=(character("aki", "plaza"), character("haru", "plaza"), character("natsu", "plaza")),
            rules=_starving_rules(),
        )
        world.pass_ticks(1)
        world.scope.run(lambda session: _vote_opened_and_aki_votes_for_haru(session))

        world.pass_ticks(1)

        exile = world.read(lambda session: session.aggregates().group_decision(_EXILE).memento())
        assert (_HARU in exile.choices, exile.ballots) == (False, frozenset())

    def test_person_who_falls_is_still_undecided_until_death(self) -> None:
        """飢えて倒れた 1 tick 目は、猶予が残っているので、ハルの結末はまだ決まらない。"""
        world = _World(characters=(character("haru", "plaza"),), rules=_starving_rules())

        world.pass_ticks(1)

        assert world.read(lambda session: session.facts().outcomes().is_undecided(_HARU))
        assert world.events_of(PersonOutcomeDecidedEvent) == []


def _vote_opened_and_aki_votes_for_haru(session: WorldSession) -> None:
    exile = session.aggregates().group_decision(_EXILE)
    exile.start(
        frozenset({_AKI, _HARU, _NATSU}),
        frozenset({_AKI, _HARU, _NATSU}),
    )
    exile.cast(_AKI, VoteFor(_HARU))


def _starving_rules(departed_persons_act: bool = False) -> WorldRules:
    base = world_rules_for_tests()
    return replace(
        base,
        hunger=replace(base.hunger, per_tick=HungerAmount(1), limit=HungerAmount(1), starvation_damage=Damage(9999)),
        death=DeathRule(grace=Ticks(1)),
        departed_persons_act=departed_persons_act,
    )


def _aki_and_haru(*, rules: WorldRules) -> _World:
    return _World(characters=(character("aki", "mine"), character("haru", "plaza")), rules=rules)


class TestAcceptWorldTimePassageStopsTheBodyOfPersonWhoLeft:
    """AcceptWorldTimePassage が、作者の結末が決まって世界から外れた人の体の時間を進めず、世界に残る人の体の時間だけを進めることを保証する。

    どの世界も、1 tick で空腹が限界 1 に達して飢えで倒れ、倒れてから 1 tick で死ぬ値にしてある。
    """

    def test_person_who_left_while_down_does_not_die(self) -> None:
        """気を失ったまま救出の結末で外れたアキは、倒れてから死ぬまでの猶予 1 tick を過ぎる 3 tick を進めても、倒れたままで PersonDiedEvent は出ない。"""
        world = _aki_and_haru(rules=_starving_rules())
        world.knock_down(_AKI)
        world.leave_by_rescue(_AKI)

        world.pass_ticks(3)

        assert isinstance(world.vitals_of(_AKI)[0], Down)
        assert [event.person for event in world.events_of(PersonDiedEvent)] == [_HARU]

    def test_person_who_left_awake_grows_no_hungrier(self) -> None:
        """起きたまま外れたアキは、3 tick 進めても空腹は 0 のままで、空腹の段階も変わらず、飢えの痛手も受けない。"""
        world = _aki_and_haru(rules=_starving_rules())
        world.leave_by_rescue(_AKI)

        world.pass_ticks(3)

        assert world.vitals_of(_AKI) == (Alive(), HungerAmount(0))
        assert [event.person for event in world.events_of(HungerLevelChangedEvent) if event.person == _AKI] == []
        assert [event.person for event in world.events_of(PersonDamagedEvent) if event.person == _AKI] == []

    def test_person_who_left_is_neither_given_death_nor_placed_as_departed(self) -> None:
        """去った人が動く世界で時間を進めても、気を失ったまま外れたアキは死なずに救出のまま残り、去った人として置かれない。"""
        world = _aki_and_haru(rules=_starving_rules(departed_persons_act=True))
        world.knock_down(_AKI)
        world.leave_by_rescue(_AKI)

        world.pass_ticks(3)

        assert world.read(lambda session: session.facts().outcomes().outcome_of(_AKI)) == DeclaredOutcome(_RESCUED)
        occupants = world.read(lambda session: session.facts().whereabouts().occupants_at(spot("mine")))
        assert DepartedPerson(_AKI) not in occupants and PersonBody(_AKI) not in occupants

    def test_person_still_in_the_world_keeps_starving_and_dies(self) -> None:
        """アキが外れても、広場に残るハルは 1 tick 目に飢えで倒れ、2 tick 目に死ぬ。"""
        world = _aki_and_haru(rules=_starving_rules())
        world.leave_by_rescue(_AKI)

        world.pass_ticks(2)

        died = world.events_of(PersonDiedEvent)
        assert [(event.person, event.died_at) for event in died] == [(_HARU, WorldTick(2))]


class TestAcceptWorldTimePassagePlacesTheDeparted:
    """AcceptWorldTimePassage が、去った人が動く世界でだけ、死んだ人を死んだのと同じ確定で去った人として体のそばに置くことを保証する (#2531)。

    どの世界も、1 tick で空腹が限界 1 に達して飢えで倒れ、倒れてから 1 tick で死ぬ値にしてある。死への反応のハンドラは配線していない。
    """

    def test_person_who_dies_is_placed_as_departed_in_the_same_commit(self) -> None:
        """去った人が動く世界で、坑道のアキと広場のハルが 2 tick 目に飢えで死ぬと、その時間の経過の確定に、2 人の PersonDiedEvent と、去ったアキを坑道に、去ったハルを広場に置く OccupantPlacedEvent が並んで届く。"""
        world = _aki_and_haru(rules=_starving_rules(departed_persons_act=True))
        world.pass_ticks(1)
        before = len(world.events)

        world.pass_ticks(1)

        committed = world.events[before:]
        assert {event.person for event in committed if isinstance(event, PersonDiedEvent)} == {_AKI, _HARU}
        assert {(event.occupant, event.spot) for event in committed if isinstance(event, OccupantPlacedEvent)} == {
            (DepartedPerson(_AKI), _MINE),
            (DepartedPerson(_HARU), _PLAZA),
        }

    def test_departed_person_is_placed_only_once_as_time_goes_on(self) -> None:
        """去った人が動く世界で、アキとハルが死んだあとさらに 3 tick 進めても落ちず、去った人を置く OccupantPlacedEvent は 1 人 1 件だけで、去ったハルは広場にいる。"""
        world = _aki_and_haru(rules=_starving_rules(departed_persons_act=True))

        world.pass_ticks(5)

        placed = [event.occupant for event in world.events_of(OccupantPlacedEvent)]
        assert sorted(placed, key=str) == [DepartedPerson(_AKI), DepartedPerson(_HARU)]
        assert world.read(lambda session: session.facts().whereabouts().spot_of(DepartedPerson(_HARU))) == _PLAZA

    def test_nobody_is_placed_where_departed_people_do_not_act(self) -> None:
        """去った人が動かない世界では、アキとハルが死んでも去った人は置かれず、OccupantPlacedEvent は出ない。"""
        world = _aki_and_haru(rules=_starving_rules())

        world.pass_ticks(2)

        assert {event.person for event in world.events_of(PersonDiedEvent)} == {_AKI, _HARU}
        assert world.events_of(OccupantPlacedEvent) == []


class TestAcceptWorldTimePassageItems:
    """AcceptWorldTimePassage が、持つ時間が過ぎた品物を、持ち主の荷か置かれた地面から外して世界から出すことを保証する。"""

    def test_carried_item_past_its_time_leaves_the_pack_and_runs_out(self) -> None:
        """油が 5 tick 持つランプを持った人がいて、5 tick 進めると、ランプは荷から外れ、ItemRanOutEvent が持ち主の名で出る。"""
        world = _World(characters=(_haru_carrying(_LAMP),), item_specs=(_LAMP,))
        (lamp,) = world.carried_by_haru()

        world.pass_ticks(5)

        assert world.carried_by_haru() == ()
        ran_out = world.events_of(ItemRanOutEvent)
        assert [(event.item, event.where, event.at) for event in ran_out] == [(lamp, CarriedBy(_HARU), WorldTick(5))]

    def test_held_item_past_its_time_leaves_the_hands(self) -> None:
        """手に持ったランプも、5 tick 進めると手から外れ、ItemGivenUpEvent が was_held=True で出る。"""
        held_lamp = replace(_haru_carrying(_LAMP), initial_held=(_LAMP.item_spec_id,))
        world = _World(characters=(held_lamp,), item_specs=(_LAMP,))
        (lamp,) = world.carried_by_haru()

        world.pass_ticks(5)

        assert world.carried_by_haru() == ()
        given_up = world.events_of(ItemGivenUpEvent)
        assert [(event.item, event.was_held) for event in given_up] == [(lamp, True)]

    def test_item_that_ran_out_is_gone_from_the_world(self) -> None:
        """切れたランプは世界から出て、次の範囲では引けない (AggregateNotInWorldException)。"""
        world = _World(characters=(_haru_carrying(_LAMP),), item_specs=(_LAMP,))
        (lamp,) = world.carried_by_haru()

        world.pass_ticks(5)

        with pytest.raises(AggregateNotInWorldException):
            world.read(lambda session: session.facts().item(lamp))

    def test_item_on_the_ground_past_its_time_leaves_the_ground(self) -> None:
        """地面に置いたランプも、世界に出てから 5 tick 進めると地面から外れ、ItemRanOutEvent が場所の名で出る。"""
        world = _World(characters=(_haru_carrying(_LAMP),), item_specs=(_LAMP,))
        (lamp,) = world.carried_by_haru()

        def drop(session: WorldSession) -> None:
            session.aggregates().inventory(_HARU).give_up(lamp, WorldTick(0))
            session.aggregates().ground_items(_PLAZA).place(lamp)

        world.scope.run(drop)

        world.pass_ticks(5)

        assert world.read(lambda session: session.facts().ground_items(_PLAZA).items()) == ()
        ran_out = world.events_of(ItemRanOutEvent)
        assert [(event.item, event.where) for event in ran_out] == [(lamp, LyingAt(_PLAZA))]

    def test_item_with_time_left_stays_where_it_is(self) -> None:
        """5 tick 持つランプは、4 tick 進めただけでは荷に残り、ItemRanOutEvent も出ない。"""
        world = _World(characters=(_haru_carrying(_LAMP),), item_specs=(_LAMP,))
        (lamp,) = world.carried_by_haru()

        world.pass_ticks(4)

        assert world.carried_by_haru() == (lamp,)
        assert world.events_of(ItemRanOutEvent) == []

    def test_item_that_lasts_indefinitely_stays(self) -> None:
        """持つ時間の無い縄は、ランプが切れる tick を過ぎても荷に残る。"""
        world = _World(characters=(_haru_carrying(_ROPE, _LAMP),), item_specs=(_ROPE, _LAMP))
        rope, _lamp = world.carried_by_haru()

        world.pass_ticks(6)

        assert world.carried_by_haru() == (rope,)

    def test_item_time_is_counted_at_the_tick_after_the_clock_advanced(self) -> None:
        """1 tick 持つ品物は、1 回目で切れる。時計を進める前の時刻で数えると、1 回目では切れない。"""
        candle = replace(item_spec("candle"), lasts=lasting(1, "蝋燭が燃え尽きた"))
        world = _World(characters=(_haru_carrying(candle),), item_specs=(candle,))

        world.pass_ticks(1)

        assert world.carried_by_haru() == ()


class TestAcceptWorldTimePassageStopsTheItemsOfPersonWhoLeft:
    """AcceptWorldTimePassage が、世界から外れた人の荷の品物の時間を進めず、世界に残る人の品物だけを切らすことを保証する。"""

    def test_lamp_carried_out_of_the_world_never_runs_out(self) -> None:
        """油が 5 tick もつランプを持ったまま救出の結末で外れたハルは、6 tick 進めてもランプを持ったままで、ItemRanOutEvent は出ない。"""
        world = _World(characters=(_haru_carrying(_LAMP),), item_specs=(_LAMP,))
        (lamp,) = world.carried_by_haru()
        world.leave_by_rescue(_HARU)

        world.pass_ticks(6)

        assert world.carried_by_haru() == (lamp,)
        assert world.events_of(ItemRanOutEvent) == []

    def test_lamp_of_person_still_in_the_world_runs_out(self) -> None:
        """ランプを持ったアキが外れても、同じランプを持って広場に残るハルのランプは 5 tick 目に切れる。"""
        aki = replace(character("aki", "mine"), initial_items=(_LAMP.item_spec_id,))
        world = _World(characters=(aki, _haru_carrying(_LAMP)), item_specs=(_LAMP,))
        world.leave_by_rescue(_AKI)

        world.pass_ticks(5)

        ran_out = world.events_of(ItemRanOutEvent)
        assert [(event.where, event.at) for event in ran_out] == [(CarriedBy(_HARU), WorldTick(5))]


class TestAcceptWorldTimePassageWeather:
    """AcceptWorldTimePassage が、天候を宣言の移り変わりに従って変えることを保証する。

    ChangesEvery(ticks=N) の世界では、時計が進んだあとの時刻が N の倍数 (tick 0 から数えて N, 2N, ...) のときだけ
    facts.random() から 1 回引いて次の天候を選ぶ。NoChange の世界と、天候を宣言しない世界では引かない。
    """

    def test_world_without_weather_can_pass_time(self) -> None:
        """天候を宣言しない世界でも、時間を進められる。"""
        world = _World(weather=NoWeather())

        world.pass_ticks(3)

        assert world.read(_now) == WorldTick(3)

    def test_weather_that_never_changes_draws_nothing(self) -> None:
        """NoChange の天候は、時間を進めても乱数を引かず、初めの晴れのまま。"""
        world = _World(weather=_weather(NoChange()), fractions=())

        world.pass_ticks(4)

        assert _weather_now(world) == WeatherState(WeatherType.CLEAR)

    def test_weather_changes_only_at_multiples_of_its_ticks(self) -> None:
        """3 tick ごとに変わる天候は、1, 2 tick 目には引かず、3 tick 目に 1 回引いた値 (0.8 は晴れの次の曇り) で変わる。"""
        world = _World(weather=_weather(ChangesEvery(Ticks(3), CLEAR_TURNS_CLOUDY_ONE_IN_FOUR)), fractions=(0.8,))

        world.pass_ticks(2)
        before = _weather_now(world)
        world.pass_ticks(1)

        assert before == WeatherState(WeatherType.CLEAR)
        assert _weather_now(world) == WeatherState(WeatherType.CLOUDY)


_DAWN = TextWithUnassignedPeople("空が白み、朝になった。")
_DAWN_AT_TICK_1 = DayNightDeclaration(
    ticks_per_day=Ticks(4),
    starts_at=TimeOfDay(0),
    phases=(
        DayPhaseDeclaration(
            name=DayPhaseName("night"),
            display_name=DisplayName("night"),
            begins_at=TimeOfDay(0),
            dark=True,
            announcement=NoAnnouncement(),
            audience=EveryoneAwake(),
        ),
        DayPhaseDeclaration(
            name=DayPhaseName("morning"),
            display_name=DisplayName("morning"),
            begins_at=TimeOfDay(1),
            dark=False,
            announcement=_DAWN,
            audience=EveryoneAwake(),
        ),
    ),
)
_AKI = PersonId("aki")


class TestAcceptWorldTimePassageDayPhase:
    """AcceptWorldTimePassage で時間帯が変わると、その tick を進め終えた世界で起きている人にだけ、時間帯の知らせが届くことを保証する。"""

    def _dawn(self, world: _World) -> tuple[_ObservationsReceived, PerceptionReportsReceived]:
        received = _ObservationsReceived()
        reports = PerceptionReportsReceived()
        deliver = DeliverPerception(
            world.scope, ObservationExit(_WORLD, _DAWN_AT_TICK_1, clock_wording(), received), reports
        )
        world.distributor.register_receiver(DeliverPerceptionOfCommittedEvents(world.scope, world.design, deliver))
        world.pass_ticks(1)
        return received, reports

    def test_morning_reaches_only_the_person_awake(self) -> None:
        """朝に入ると、広場で起きているハルに「空が白み、朝になった。」が届き、同じ広場で気を失っているアキには届かない。"""
        world = _World(characters=(character("haru", "plaza"), character("aki", "plaza")), day_night=_DAWN_AT_TICK_1)
        world.scope.run(
            lambda session: (
                session.aggregates()
                .vitals(_AKI)
                .take_damage(Damage(999), WorldTick(0), WorldHappening(), happened=UNWATCHED)
            )
        )

        received, _ = self._dawn(world)

        assert received.people_told("空が白み、朝になった。") == [_HARU]

    def test_fainted_person_does_not_keep_the_morning_for_later(self) -> None:
        """気を失っているアキには、朝の知らせが起きてから知る知らせとしてたまらない。"""
        world = _World(characters=(character("haru", "plaza"), character("aki", "plaza")), day_night=_DAWN_AT_TICK_1)
        world.scope.run(
            lambda session: (
                session.aggregates()
                .vitals(_AKI)
                .take_damage(Damage(999), WorldTick(0), WorldHappening(), happened=UNWATCHED)
            )
        )

        self._dawn(world)

        assert world.read(lambda session: session.facts().missed_notices(_AKI).notices()) == ()

    def test_person_fainting_in_the_tick_of_dawn_is_not_an_addressee_of_the_morning(self) -> None:
        """朝に入る tick に飢えで倒れたハルは、tick を進め終えた時点で倒れているので、朝の知らせの相手に入らず、届かず、起きてから知る知らせにもたまらない。"""
        base = world_rules_for_tests()
        starving = replace(
            base,
            hunger=replace(
                base.hunger, per_tick=HungerAmount(1), limit=HungerAmount(1), starvation_damage=Damage(9999)
            ),
        )
        world = _World(characters=(character("haru", "plaza"),), rules=starving, day_night=_DAWN_AT_TICK_1)

        received, reports = self._dawn(world)

        assert world.read(lambda session: session.facts().vitals(_HARU).is_down())
        assert [
            result.stimulus.addressed_to
            for report in reports.reports
            for result in report.stimuli
            if result.stimulus.text == "空が白み、朝になった。"
        ] == [frozenset()]
        assert received.people_told("空が白み、朝になった。") == []
        assert world.read(lambda session: session.facts().missed_notices(_HARU).notices()) == ()


@final
class _ObservationsReceived:
    def __init__(self) -> None:
        self._received: list[tuple[PersonId, Observation]] = []

    def receive(self, person: PersonId, observation: Observation) -> None:
        self._received.append((person, observation))

    def people_told(self, template: str) -> list[PersonId]:
        return [
            person
            for person, observation in self._received
            if isinstance(observation.body, TextWithPeople) and observation.body.template == template
        ]
