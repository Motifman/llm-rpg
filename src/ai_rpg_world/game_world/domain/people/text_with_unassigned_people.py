from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from string import Formatter
from typing import Protocol, TypeVar, final

from ai_rpg_world.game_world.domain.exception.people_exception import PlaceholderNamesTwoPeopleException
from ai_rpg_world.game_world.domain.people._person_placeholders import person_placeholders_in
from ai_rpg_world.game_world.domain.people.person_ref import PersonAssignedInText
from ai_rpg_world.game_world.domain.people.text_about_people import TextAboutPeople
from ai_rpg_world.game_world.domain.people.text_with_assigned_people import TextWithAssignedPeople
from ai_rpg_world.game_world.domain.value_object import PersonId

_Read = TypeVar("_Read")


class NameInText(Protocol):
    @property
    def text(self) -> str: ...


@final
@dataclass(frozen=True)
class TextWithUnassignedPeople:
    template: str

    def __post_init__(self) -> None:
        person_placeholders_in(self.template)

    @classmethod
    def literal(cls, text: str) -> TextWithUnassignedPeople:
        return cls(_as_letters(text))

    def with_names(self, names: Mapping[str, NameInText]) -> TextWithUnassignedPeople:
        rebuilt: list[str] = []
        for literal, field_name, _, _ in Formatter().parse(self.template):
            rebuilt.append(_as_letters(literal))
            if field_name is None:
                continue
            rebuilt.append(_as_letters(names[field_name].text) if field_name in names else f"{{{field_name}}}")
        return TextWithUnassignedPeople("".join(rebuilt))

    def with_text(self, placeholder: str, text: TextWithUnassignedPeople) -> TextWithUnassignedPeople:
        return self.with_texts({placeholder: text})

    def with_texts(self, texts: Mapping[str, TextWithUnassignedPeople]) -> TextWithUnassignedPeople:
        rebuilt: list[str] = []
        for literal, field_name, _, _ in Formatter().parse(self.template):
            rebuilt.append(_as_letters(literal))
            if field_name is None:
                continue
            rebuilt.append(texts[field_name].template if field_name in texts else f"{{{field_name}}}")
        return TextWithUnassignedPeople("".join(rebuilt))

    def about_with_text(
        self, placeholder: str, text: TextAboutPeople, people: Mapping[str, PersonId]
    ) -> TextAboutPeople:
        combined = self.with_text(placeholder, text.template)
        placeholders = combined.placeholders()
        inserted = text.people if placeholder in self.placeholders() else {}
        for key in sorted(people.keys() & inserted.keys() & placeholders):
            if people[key] != inserted[key]:
                raise PlaceholderNamesTwoPeopleException(
                    f"{{{key}}} names {people[key].value} and {inserted[key].value}"
                )
        merged = {**inserted, **people}
        return combined.about({key: person for key, person in merged.items() if key in placeholders})

    def about_named(self, people: Mapping[str, PersonId], names: Mapping[str, NameInText]) -> TextAboutPeople:
        named = self.with_names(names)
        placeholders = named.placeholders()
        return named.about({key: person for key, person in people.items() if key in placeholders})

    def followed_by(self, other: TextWithUnassignedPeople) -> TextWithUnassignedPeople:
        return TextWithUnassignedPeople(self.template + other.template)

    def placeholders(self) -> frozenset[str]:
        return person_placeholders_in(self.template)

    def explains(self) -> bool:
        return True

    def placeholders_read_as(self, read: Callable[[str, str], _Read]) -> frozenset[_Read]:
        return frozenset(read(placeholder, self.template) for placeholder in self.placeholders())

    def about_each(self, person_of: Callable[[str, str], PersonId]) -> TextAboutPeople:
        return self.about({placeholder: person_of(placeholder, self.template) for placeholder in self.placeholders()})

    def assign(self, people: Mapping[str, PersonAssignedInText]) -> TextWithAssignedPeople:
        return TextWithAssignedPeople(template=self.template, people=people)

    def about(self, people: Mapping[str, PersonId]) -> TextAboutPeople:
        return TextAboutPeople(template=self, people=people)


def _as_letters(text: str) -> str:
    return text.replace("{", "{{").replace("}", "}}")
