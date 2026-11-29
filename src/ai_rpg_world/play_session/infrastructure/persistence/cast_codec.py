from __future__ import annotations

from typing import final

from ai_rpg_world.being.contract_json.entry_json import (
    environment_entry_from_json,
    environment_entry_to_json,
    orientation_from_json,
    orientation_to_json,
)
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId
from ai_rpg_world.persistence.json_parts import exact_fields, json_str, ordered_items
from ai_rpg_world.play_session.domain.cast import CastBriefing, CastMember, CastMemento


def _member_from_json(raw: object) -> CastMember:
    fields = exact_fields(raw, ("person", "being_id", "being_name"))
    return CastMember(
        PersonId(json_str(fields["person"])), BeingId(json_str(fields["being_id"])), json_str(fields["being_name"])
    )


def _briefing_from_json(raw: object) -> CastBriefing:
    fields = exact_fields(raw, ("person", "entry", "orientation"))
    return CastBriefing(
        PersonId(json_str(fields["person"])),
        environment_entry_from_json(fields["entry"]),
        orientation_from_json(fields["orientation"]),
    )


@final
class CastCodec:
    kind = "cast"
    version = 1
    memento_type = CastMemento

    def to_json(self, memento: CastMemento) -> object:
        return {
            "world": memento.world.value,
            "environment_name": memento.environment_name,
            "members": [
                {"person": m.person.value, "being_id": m.being_id.value, "being_name": m.being_name}
                for m in memento.members
            ],
            "briefings": [
                {
                    "person": b.person.value,
                    "entry": environment_entry_to_json(b.entry),
                    "orientation": orientation_to_json(b.orientation),
                }
                for b in memento.briefings
            ],
        }

    def from_json(self, raw: object) -> CastMemento:
        fields = exact_fields(raw, ("world", "environment_name", "members", "briefings"))
        return CastMemento(
            world=WorldId(json_str(fields["world"])),
            environment_name=json_str(fields["environment_name"]),
            members=ordered_items(fields["members"], _member_from_json),
            briefings=ordered_items(fields["briefings"], _briefing_from_json),
        )
