from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.monster import (
    MonsterInLight,
    MonsterKill,
    MonsterSpawnRecordsMemento,
    SpawnedMonster,
)
from ai_rpg_world.game_world.domain.value_object import MonsterId, MonsterSpawnId, SpotId
from ai_rpg_world.game_world.infrastructure.persistence.json_parts import (
    person_id_from_json,
    world_id_from_json,
    world_tick_from_json,
)
from ai_rpg_world.persistence.json_parts import (
    enum_from_json,
    enum_to_json,
    exact_fields,
    json_bool,
    json_str,
    ordered_items,
)


def _kill_from_json(raw: object) -> MonsterKill:
    fields = exact_fields(raw, ("monster", "spawn", "killed_by", "at"))
    return MonsterKill(
        monster=MonsterId(json_str(fields["monster"])),
        spawn=MonsterSpawnId(json_str(fields["spawn"])),
        killed_by=person_id_from_json(fields["killed_by"]),
        at=world_tick_from_json(fields["at"]),
    )


def _spawned_from_json(raw: object) -> SpawnedMonster:
    fields = exact_fields(raw, ("monster", "spawn", "in_world"))
    return SpawnedMonster(
        monster=MonsterId(json_str(fields["monster"])),
        spawn=MonsterSpawnId(json_str(fields["spawn"])),
        in_world=json_bool(fields["in_world"]),
    )


def _in_light_from_json(raw: object) -> MonsterInLight:
    fields = exact_fields(raw, ("monster", "spot", "lighting"))
    return MonsterInLight(
        monster=MonsterId(json_str(fields["monster"])),
        spot=SpotId(json_str(fields["spot"])),
        lighting=enum_from_json(fields["lighting"], Lighting),
    )


@final
class MonsterSpawnRecordsCodec:
    kind = "monster_spawn_records"
    version = 2
    memento_type = MonsterSpawnRecordsMemento

    def to_json(self, memento: MonsterSpawnRecordsMemento) -> object:
        return {
            "world_id": memento.world_id.value,
            "spawned": [
                {"monster": spawned.monster.value, "spawn": spawned.spawn.value, "in_world": spawned.in_world}
                for spawned in memento.spawned
            ],
            "kills": [
                {
                    "monster": kill.monster.value,
                    "spawn": kill.spawn.value,
                    "killed_by": kill.killed_by.value,
                    "at": kill.at.value,
                }
                for kill in memento.kills
            ],
            "in_light": [
                {"monster": seen.monster.value, "spot": seen.spot.value, "lighting": enum_to_json(seen.lighting)}
                for seen in memento.in_light
            ],
        }

    def from_json(self, raw: object) -> MonsterSpawnRecordsMemento:
        fields = exact_fields(raw, ("world_id", "spawned", "kills", "in_light"))
        return MonsterSpawnRecordsMemento(
            world_id=world_id_from_json(fields["world_id"]),
            spawned=ordered_items(fields["spawned"], _spawned_from_json),
            kills=ordered_items(fields["kills"], _kill_from_json),
            in_light=ordered_items(fields["in_light"], _in_light_from_json),
        )
