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
from ai_rpg_world.being.contract_json.text_json import text_from_json, text_to_json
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


def _description_to_json(description: Description) -> object:
    return {"heading": description.heading, "text": text_to_json(description.text)}


def _description_from_json(raw: object) -> Description:
    fields = exact_fields(raw, ("heading", "text"))
    return Description(heading=json_str(fields["heading"]), text=text_from_json(fields["text"]))


def orientation_to_json(orientation: Orientation) -> object:
    return [_description_to_json(description) for description in orientation.descriptions]


def orientation_from_json(raw: object) -> Orientation:
    return Orientation(descriptions=ordered_items(raw, _description_from_json))
