from __future__ import annotations

from typing import Protocol, final

from ai_rpg_world.being.contract import (
    UNKNOWN,
    Observation,
    ObservedTime,
    OccurrenceOrder,
    OwnAction,
    TextWithPeople,
)
from ai_rpg_world.game_world.domain.action.action_outcome_for_actor import NothingNoticed, UnsummarizedAction
from ai_rpg_world.game_world.domain.declaration.time_and_weather import (
    ClockWording,
    DayNightDeclaration,
    NoDayNight,
)
from ai_rpg_world.game_world.domain.people import TextAboutPeople
from ai_rpg_world.game_world.domain.people.people_as_seen import PeopleAsSeen
from ai_rpg_world.game_world.domain.people.text_with_assigned_people import TextWithAssignedPeople
from ai_rpg_world.game_world.domain.perception import Perceived
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId


class ObservationReceiver(Protocol):
    def receive(self, person: PersonId, observation: Observation) -> None: ...


@final
class ObservationExit:
    def __init__(
        self,
        world: WorldId,
        day_night: DayNightDeclaration | NoDayNight,
        clock: ClockWording,
        receiver: ObservationReceiver,
    ) -> None:
        self._world = world
        self._day_night = day_night
        self._clock = clock
        self._receiver = receiver

    def hand_over(self, perceived: Perceived) -> None:
        self._receiver.receive(perceived.perceiver, self.observation_of(perceived))

    def observation_of(self, perceived: Perceived) -> Observation:
        return Observation(
            body=text_with_people(perceived.text),
            route=perceived.route(),
            time=self._clock.observed_time_at(perceived.happened_at, self._day_night),
            subject_is_self=False,
            subject_name=UNKNOWN,
            source=UNKNOWN,
            place=UNKNOWN,
            addressed_to_self=perceived.addressed_to_perceiver,
            wants_wake=perceived.calls_attention,
            order=OccurrenceOrder(environment=self._world.value, value=perceived.happened_at.value),
        )


def text_with_people(text: TextWithAssignedPeople) -> TextWithPeople:
    return TextWithPeople(
        template=text.template, people={key: person.for_being() for key, person in text.people.items()}
    )


def noticed_by_actor(
    noticed: TextAboutPeople | NothingNoticed, view: PeopleAsSeen, time: ObservedTime, order: OccurrenceOrder
) -> Observation | None:
    match noticed:
        case NothingNoticed():
            return None
        case _:
            return own_action_observation(text_with_people(noticed.seen_by(view)), time, order)


def own_action_observation(body: str | TextWithPeople, time: ObservedTime, order: OccurrenceOrder) -> Observation:
    return Observation(
        body=body,
        route=OwnAction(),
        time=time,
        subject_is_self=True,
        subject_name=UNKNOWN,
        source=UNKNOWN,
        place=UNKNOWN,
        addressed_to_self=True,
        order=order,
    )


def action_summary_of(summary: TextAboutPeople | UnsummarizedAction, view: PeopleAsSeen) -> TextWithPeople | None:
    match summary:
        case UnsummarizedAction():
            return None
        case _:
            return text_with_people(summary.seen_by(view))
