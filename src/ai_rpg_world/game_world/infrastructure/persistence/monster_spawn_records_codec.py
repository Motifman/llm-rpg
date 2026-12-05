from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.monster import MonsterKill, MonsterSpawnRecordsMemento
from ai_rpg_world.game_world.domain.value_object import MonsterId, MonsterSpawnId
from ai_rpg_world.game_world.infrastructure.persistence.json_parts import (
    person_id_from_json,
    world_id_from_json,
    world_tick_from_json,
)
from ai_rpg_world.persistence.json_parts import exact_fields, json_str, ordered_items


def _kill_from_json(raw: object) -> MonsterKill:
    fields = exact_fields(raw, ("monster", "spawn", "killed_by", "at"))
    return MonsterKill(
        monster=MonsterId(json_str(fields["monster"])),
        spawn=MonsterSpawnId(json_str(fields["spawn"])),
        killed_by=person_id_from_json(fields["killed_by"]),
        at=world_tick_from_json(fields["at"]),
    )


@final
class MonsterSpawnRecordsCodec:
    kind = "monster_spawn_records"
    version = 1
    memento_type = MonsterSpawnRecordsMemento

    def to_json(self, memento: MonsterSpawnRecordsMemento) -> object:
        return {
            "world_id": memento.world_id.value,
            "kills": [
                {
                    "monster": kill.monster.value,
                    "spawn": kill.spawn.value,
                    "killed_by": kill.killed_by.value,
                    "at": kill.at.value,
                }
                for kill in memento.kills
            ],
        }

    def from_json(self, raw: object) -> MonsterSpawnRecordsMemento:
        fields = exact_fields(raw, ("world_id", "kills"))
        return MonsterSpawnRecordsMemento(
            world_id=world_id_from_json(fields["world_id"]), kills=ordered_items(fields["kills"], _kill_from_json)
        )
