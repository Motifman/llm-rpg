from __future__ import annotations

from ai_rpg_world.being.contract import (
    Description,
    EnvironmentEntry,
    Introduction,
    Orientation,
    PersonInText,
    TextWithPeople,
    UnidentifiedPerson,
)
from ai_rpg_world.persistence.json_parts import (
    exact_fields,
    json_int,
    json_str,
    keyed_items,
    optional_from_json,
    ordered_items,
)
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException


def _introduction_to_json(introduction: Introduction) -> object:
    return {"name": introduction.name, "relation_note": introduction.relation_note}


def _introduction_from_json(raw: object) -> Introduction:
    fields = exact_fields(raw, ("name", "relation_note"))
    return Introduction(
        name=json_str(fields["name"]), relation_note=optional_from_json(fields["relation_note"], json_str)
    )


def environment_entry_to_json(entry: EnvironmentEntry) -> object:
    return {
        "environment_name": entry.environment_name,
        "imposed_goal": entry.imposed_goal,
        "introductions": [_introduction_to_json(introduction) for introduction in entry.introductions],
        "known_facts": entry.known_facts,
    }


def environment_entry_from_json(raw: object) -> EnvironmentEntry:
    fields = exact_fields(raw, ("environment_name", "imposed_goal", "introductions", "known_facts"))
    return EnvironmentEntry(
        environment_name=json_str(fields["environment_name"]),
        imposed_goal=optional_from_json(fields["imposed_goal"], json_str),
        introductions=ordered_items(fields["introductions"], _introduction_from_json),
        known_facts=optional_from_json(fields["known_facts"], json_str),
    )


def _person_to_json(person: PersonInText | UnidentifiedPerson) -> object:
    if isinstance(person, UnidentifiedPerson):
        return None
    return {"handle": person.handle, "appearance": person.appearance, "visible_name": person.visible_name}


def _person_from_json(raw: object) -> PersonInText | UnidentifiedPerson:
    if raw is None:
        return UnidentifiedPerson()
    fields = exact_fields(raw, ("handle", "appearance", "visible_name"))
    return PersonInText(
        handle=json_int(fields["handle"]),
        appearance=json_str(fields["appearance"]),
        visible_name=optional_from_json(fields["visible_name"], json_str),
    )


def _text_to_json(text: str | TextWithPeople) -> object:
    if isinstance(text, str):
        return text
    return {"template": text.template, "people": {name: _person_to_json(p) for name, p in text.people.items()}}


def _text_from_json(raw: object) -> str | TextWithPeople:
    if isinstance(raw, str):
        return raw
    if not isinstance(raw, dict):
        raise StoredMementoUnreadableException(f"expected a text or a text with people, got {raw!r}")
    fields = exact_fields(raw, ("template", "people"))
    return TextWithPeople(
        template=json_str(fields["template"]), people=keyed_items(fields["people"], str, _person_from_json)
    )


def _description_to_json(description: Description) -> object:
    return {"heading": description.heading, "text": _text_to_json(description.text)}


def _description_from_json(raw: object) -> Description:
    fields = exact_fields(raw, ("heading", "text"))
    return Description(heading=json_str(fields["heading"]), text=_text_from_json(fields["text"]))


def orientation_to_json(orientation: Orientation) -> object:
    return [_description_to_json(description) for description in orientation.descriptions]


def orientation_from_json(raw: object) -> Orientation:
    return Orientation(descriptions=ordered_items(raw, _description_from_json))
