"""環境が人の穴で渡した人を、Being が何と呼ぶか (D1928)。"""

from __future__ import annotations

from ai_rpg_world.being.contract import PersonPlaceholderValue, ReaderInText, TextWithPeople, UnidentifiedPerson

SOMEONE = "誰か"
YOU = "あなた"


def name_for(person: PersonPlaceholderValue) -> str:
    if isinstance(person, ReaderInText):
        return YOU
    if isinstance(person, UnidentifiedPerson):
        return SOMEONE
    return person.visible_name or person.appearance


def text_naming_people(text: TextWithPeople) -> str:
    return text.template.format_map({key: name_for(person) for key, person in text.people.items()})


__all__ = ["SOMEONE", "YOU", "name_for", "text_naming_people"]
