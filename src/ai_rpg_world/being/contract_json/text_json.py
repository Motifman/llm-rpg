from __future__ import annotations

from ai_rpg_world.being.contract import (
    PersonInText,
    PersonPlaceholderValue,
    ReaderInText,
    TextWithPeople,
    UnidentifiedPerson,
)
from ai_rpg_world.persistence.json_parts import exact_fields, json_int, json_str, keyed_items, optional_from_json
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException

_READER = "reader"


def _person_to_json(person: PersonPlaceholderValue) -> object:
    if isinstance(person, UnidentifiedPerson):
        return None
    if isinstance(person, ReaderInText):
        return {_READER: {}}
    return {"handle": person.handle, "appearance": person.appearance, "visible_name": person.visible_name}


def _person_from_json(raw: object) -> PersonPlaceholderValue:
    if raw is None:
        return UnidentifiedPerson()
    if isinstance(raw, dict) and _READER in raw:
        exact_fields(exact_fields(raw, (_READER,))[_READER], ())
        return ReaderInText()
    fields = exact_fields(raw, ("handle", "appearance", "visible_name"))
    return PersonInText(
        handle=json_int(fields["handle"]),
        appearance=json_str(fields["appearance"]),
        visible_name=optional_from_json(fields["visible_name"], json_str),
    )


def text_to_json(text: str | TextWithPeople) -> object:
    if isinstance(text, str):
        return text
    return {"template": text.template, "people": {name: _person_to_json(p) for name, p in text.people.items()}}


def text_from_json(raw: object) -> str | TextWithPeople:
    if isinstance(raw, str):
        return raw
    if not isinstance(raw, dict):
        raise StoredMementoUnreadableException(f"expected a text or a text with people, got {raw!r}")
    fields = exact_fields(raw, ("template", "people"))
    return TextWithPeople(
        template=json_str(fields["template"]), people=keyed_items(fields["people"], str, _person_from_json)
    )
