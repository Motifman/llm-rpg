from __future__ import annotations

from typing import final

from ai_rpg_world.being.domain.acquaintance import Acquaintance, AcquaintanceRosterMemento, HowKnown
from ai_rpg_world.being.infrastructure.persistence.being_json import being_id_from_json, optional_str_from_json
from ai_rpg_world.persistence.json_parts import (
    enum_from_json,
    enum_to_json,
    exact_fields,
    json_int,
    json_str,
    optional_from_json,
    ordered_items,
)

_FIELDS = (
    "environment_name",
    "name",
    "how_known",
    "known_since_turn",
    "name_learned_turn",
    "relation_note",
    "met_count",
    "first_met_turn",
    "last_met_turn",
)


def _acquaintance_to_json(acquaintance: Acquaintance) -> object:
    return {
        "environment_name": acquaintance.environment_name,
        "name": acquaintance.name,
        "how_known": enum_to_json(acquaintance.how_known),
        "known_since_turn": acquaintance.known_since_turn,
        "name_learned_turn": acquaintance.name_learned_turn,
        "relation_note": acquaintance.relation_note,
        "met_count": acquaintance.met_count,
        "first_met_turn": acquaintance.first_met_turn,
        "last_met_turn": acquaintance.last_met_turn,
    }


def _acquaintance_from_json(raw: object) -> Acquaintance:
    fields = exact_fields(raw, _FIELDS)
    return Acquaintance(
        environment_name=json_str(fields["environment_name"]),
        name=json_str(fields["name"]),
        how_known=enum_from_json(fields["how_known"], HowKnown),
        known_since_turn=json_int(fields["known_since_turn"]),
        name_learned_turn=optional_from_json(fields["name_learned_turn"], json_int),
        relation_note=optional_str_from_json(fields["relation_note"]),
        met_count=json_int(fields["met_count"]),
        first_met_turn=optional_from_json(fields["first_met_turn"], json_int),
        last_met_turn=optional_from_json(fields["last_met_turn"], json_int),
    )


@final
class AcquaintanceRosterCodec:
    kind = "acquaintance_roster"
    version = 1
    memento_type = AcquaintanceRosterMemento

    def to_json(self, memento: AcquaintanceRosterMemento) -> object:
        return {
            "being_id": memento.being_id.value,
            "acquaintances": [_acquaintance_to_json(a) for a in memento.acquaintances],
        }

    def from_json(self, raw: object) -> AcquaintanceRosterMemento:
        fields = exact_fields(raw, ("being_id", "acquaintances"))
        return AcquaintanceRosterMemento(
            being_id=being_id_from_json(fields["being_id"]),
            acquaintances=ordered_items(fields["acquaintances"], _acquaintance_from_json),
        )
