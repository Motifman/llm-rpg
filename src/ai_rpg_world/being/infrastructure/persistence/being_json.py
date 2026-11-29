from __future__ import annotations

from ai_rpg_world.being.domain.being_attachment import BeingAttachment
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.persistence.json_parts import exact_fields, json_str, optional_from_json, ordered_items


def being_id_from_json(raw: object) -> BeingId:
    return BeingId(json_str(raw))


def optional_str_from_json(raw: object) -> str | None:
    return optional_from_json(raw, json_str)


def persona_to_json(persona: Persona) -> object:
    return {
        "name": persona.name,
        "first_person": persona.first_person,
        "speech": persona.speech,
        "traits": list(persona.traits),
        "values": list(persona.values),
        "fears": list(persona.fears),
        "background": persona.background,
    }


def persona_from_json(raw: object) -> Persona:
    fields = exact_fields(raw, ("name", "first_person", "speech", "traits", "values", "fears", "background"))
    return Persona(
        name=json_str(fields["name"]),
        first_person=optional_str_from_json(fields["first_person"]),
        speech=optional_str_from_json(fields["speech"]),
        traits=ordered_items(fields["traits"], json_str),
        values=ordered_items(fields["values"], json_str),
        fears=ordered_items(fields["fears"], json_str),
        background=optional_str_from_json(fields["background"]),
    )


def attachment_to_json(attachment: BeingAttachment) -> object:
    return {
        "environment_id": attachment.environment_id,
        "environment_name": attachment.environment_name,
        "known_facts": attachment.known_facts,
    }


def attachment_from_json(raw: object) -> BeingAttachment:
    fields = exact_fields(raw, ("environment_id", "environment_name", "known_facts"))
    return BeingAttachment(
        environment_id=json_str(fields["environment_id"]),
        environment_name=json_str(fields["environment_name"]),
        known_facts=optional_str_from_json(fields["known_facts"]),
    )
