from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.eventing import AggregateRoot, DomainEvent, new_event_stamp
from ai_rpg_world.game_world.domain.value_object import PersonId


@final
@dataclass(frozen=True, kw_only=True)
class PersonNameLearnedEvent(DomainEvent):
    knower: PersonId
    known: PersonId


@final
@dataclass(frozen=True)
class NamesKnownByPersonMemento:
    person: PersonId
    known: frozenset[PersonId]


class NamesKnownByPerson(AggregateRoot[PersonNameLearnedEvent]):
    def __init__(self, person: PersonId, known: frozenset[PersonId]) -> None:
        super().__init__()
        self._person = person
        self._known = set(known) - {person}

    @classmethod
    def start(cls, person: PersonId, known_at_start: frozenset[PersonId]) -> NamesKnownByPerson:
        return cls(person, known_at_start)

    @classmethod
    def from_memento(cls, memento: NamesKnownByPersonMemento) -> NamesKnownByPerson:
        return cls(memento.person, memento.known)

    @property
    def person(self) -> PersonId:
        return self._person

    def memento(self) -> NamesKnownByPersonMemento:
        return NamesKnownByPersonMemento(person=self._person, known=frozenset(self._known))

    def knows(self, person: PersonId) -> bool:
        return person == self._person or person in self._known

    def learn(self, person: PersonId) -> None:
        if self.knows(person):
            return
        self._known.add(person)
        self.add_event(PersonNameLearnedEvent(**new_event_stamp(), knower=self._person, known=person))
