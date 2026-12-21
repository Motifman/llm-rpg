from __future__ import annotations

from dataclasses import dataclass, replace
from typing import final

from typing_extensions import Self

from ai_rpg_world.being.contract import Observation, ObservedTime, OccurrenceOrder, TextWithPeople
from ai_rpg_world.game_world.application.observation_exit import (
    action_summary_of,
    noticed_by_actor,
    own_action_observation,
    text_with_people,
)
from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
from ai_rpg_world.game_world.domain.action.action_outcome_for_actor import ActionOutcomeForActor
from ai_rpg_world.game_world.domain.action.action_refusal import ActionRefusal
from ai_rpg_world.game_world.domain.people import TextAboutPeople
from ai_rpg_world.game_world.domain.people.people_as_seen import PeopleAsSeen
from ai_rpg_world.game_world.domain.value_object import PersonId


@final
@dataclass(frozen=True)
class ActionDone:
    attempt: ActionAttempt
    outcome: ActionOutcomeForActor
    warnings: tuple[str, ...] = ()
    said: tuple[TextAboutPeople, ...] = ()

    def was_waiting(self) -> bool:
        return self.attempt.is_waiting()

    def succeeded(self) -> bool:
        return True

    def actor(self) -> PersonId:
        return self.attempt.actor

    def noticed_for_actor(self, view: PeopleAsSeen, time: ObservedTime, order: OccurrenceOrder) -> Observation | None:
        return noticed_by_actor(self.outcome.noticed, view, time, order)

    def summary_for_actor(self, view: PeopleAsSeen) -> TextWithPeople | None:
        return action_summary_of(self.outcome.summary, view)

    def warned(self, warnings: tuple[str, ...]) -> Self:
        return replace(self, warnings=warnings)

    def summary_texts(self) -> tuple[TextAboutPeople, ...]:
        return self.outcome.summary_texts()

    def after_saying(self, said: tuple[TextAboutPeople, ...]) -> Self:
        return replace(self, said=said)

    def said_by_actor(self, view: PeopleAsSeen, time: ObservedTime, order: OccurrenceOrder) -> tuple[Observation, ...]:
        return tuple(own_action_observation(text_with_people(words.seen_by(view)), time, order) for words in self.said)

    def warnings_for_actor(self, time: ObservedTime, order: OccurrenceOrder) -> tuple[Observation, ...]:
        return tuple(own_action_observation(warning, time, order) for warning in self.warnings)


@final
@dataclass(frozen=True)
class ActionRefused:
    refusal: ActionRefusal
    outcome: ActionOutcomeForActor
    warnings: tuple[str, ...] = ()
    said: tuple[TextAboutPeople, ...] = ()

    def was_waiting(self) -> bool:
        return False

    def succeeded(self) -> bool:
        return False

    def actor(self) -> PersonId:
        return self.refusal.attempt.actor

    def noticed_for_actor(self, view: PeopleAsSeen, time: ObservedTime, order: OccurrenceOrder) -> Observation | None:
        return noticed_by_actor(self.outcome.noticed, view, time, order)

    def summary_for_actor(self, view: PeopleAsSeen) -> TextWithPeople | None:
        return action_summary_of(self.outcome.summary, view)

    def warned(self, warnings: tuple[str, ...]) -> Self:
        return replace(self, warnings=warnings)

    def summary_texts(self) -> tuple[TextAboutPeople, ...]:
        return self.outcome.summary_texts()

    def after_saying(self, said: tuple[TextAboutPeople, ...]) -> Self:
        return replace(self, said=said)

    def said_by_actor(self, view: PeopleAsSeen, time: ObservedTime, order: OccurrenceOrder) -> tuple[Observation, ...]:
        return tuple(own_action_observation(text_with_people(words.seen_by(view)), time, order) for words in self.said)

    def warnings_for_actor(self, time: ObservedTime, order: OccurrenceOrder) -> tuple[Observation, ...]:
        return tuple(own_action_observation(warning, time, order) for warning in self.warnings)


ActionReply = ActionDone | ActionRefused
