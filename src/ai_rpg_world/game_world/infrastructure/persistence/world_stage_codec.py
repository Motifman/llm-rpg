from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.value_object import WorldStageId
from ai_rpg_world.game_world.domain.world_progress import WorldStageChange, WorldStageMemento
from ai_rpg_world.game_world.infrastructure.persistence.json_parts import world_id_from_json, world_tick_from_json
from ai_rpg_world.persistence.json_parts import exact_fields, json_str, ordered_items


def _change_from_json(raw: object) -> WorldStageChange:
    fields = exact_fields(raw, ("before", "after", "at"))
    return WorldStageChange(
        before=WorldStageId(json_str(fields["before"])),
        after=WorldStageId(json_str(fields["after"])),
        at=world_tick_from_json(fields["at"]),
    )


@final
class WorldStageCodec:
    kind = "world_stage"
    version = 2
    memento_type = WorldStageMemento

    def to_json(self, memento: WorldStageMemento) -> object:
        return {
            "world_id": memento.world_id.value,
            "current": memento.current.value,
            "entered_at": memento.entered_at.value,
            "changes_awaiting_effect": [
                {"before": change.before.value, "after": change.after.value, "at": change.at.value}
                for change in memento.changes_awaiting_effect
            ],
        }

    def from_json(self, raw: object) -> WorldStageMemento:
        fields = exact_fields(raw, ("world_id", "current", "entered_at", "changes_awaiting_effect"))
        return WorldStageMemento(
            world_id=world_id_from_json(fields["world_id"]),
            current=WorldStageId(json_str(fields["current"])),
            entered_at=world_tick_from_json(fields["entered_at"]),
            changes_awaiting_effect=ordered_items(fields["changes_awaiting_effect"], _change_from_json),
        )
