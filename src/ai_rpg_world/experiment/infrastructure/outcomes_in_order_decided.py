from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsReceiver
from ai_rpg_world.game_world.domain.perception.occurrences_in_commit import OccurrencesInCommit
from ai_rpg_world.game_world.domain.person.person_outcomes import PersonOutcomeDecidedEvent


@final
@dataclass(frozen=True)
class OutcomeDecidedInOccurrence:
    decided: PersonOutcomeDecidedEvent
    occurrence: int


@final
class OutcomesInOrderDecided(CommittedEventsReceiver):
    def __init__(self) -> None:
        self._decided: list[OutcomeDecidedInOccurrence] = []
        self._occurrences = 0

    @property
    def decided(self) -> tuple[OutcomeDecidedInOccurrence, ...]:
        return tuple(self._decided)

    def receive(self, events: tuple[DomainEvent, ...]) -> None:
        # 黙ったまま票が締まると、追放と、残った人の勝ちが、同じ確定に入る。確定ではなく、その中の出来事で分ける
        for occurrence in OccurrencesInCommit.split(events):
            for event in occurrence.events:
                if isinstance(event, PersonOutcomeDecidedEvent):
                    self._decided.append(OutcomeDecidedInOccurrence(event, self._occurrences))
            self._occurrences += 1
