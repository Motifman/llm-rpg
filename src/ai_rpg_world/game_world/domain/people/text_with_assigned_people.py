from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import final

from ai_rpg_world.being.contract import TextWithPeople
from ai_rpg_world.game_world.domain.exception.people_exception import (
    PlaceholderNamesTwoPeopleException,
    PlaceholdersAndPeopleMismatchException,
)
from ai_rpg_world.game_world.domain.people._person_placeholders import person_placeholders_in
from ai_rpg_world.game_world.domain.people.person_ref import PersonRef, Unidentified


@final
@dataclass(frozen=True)
class TextWithAssignedPeople:
    template: str
    people: Mapping[str, PersonRef | Unidentified]

    def __post_init__(self) -> None:
        placeholders = person_placeholders_in(self.template)
        if placeholders != set(self.people):
            raise PlaceholdersAndPeopleMismatchException(
                f"placeholders {sorted(placeholders)} and people {sorted(self.people)} differ in {self.template!r}"
            )
        object.__setattr__(self, "people", MappingProxyType(dict(self.people)))

    def followed_by(self, other: TextWithAssignedPeople) -> TextWithAssignedPeople:
        for key in sorted(self.people.keys() & other.people.keys()):
            if self.people[key] != other.people[key]:
                raise PlaceholderNamesTwoPeopleException(f"{{{key}}} names two people")
        return TextWithAssignedPeople(template=self.template + other.template, people={**self.people, **other.people})

    def for_being(self) -> str | TextWithPeople:
        if not self.people:
            return self.template.format()
        return TextWithPeople(
            template=self.template, people={key: person.for_being() for key, person in self.people.items()}
        )
