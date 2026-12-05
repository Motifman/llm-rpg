from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.monster import MonsterMemento, MonsterState, Resting
from ai_rpg_world.game_world.domain.value_object import MonsterId, MonsterNumber, MonsterSpawnId, MonsterSpecId
from ai_rpg_world.game_world.infrastructure.persistence.json_parts import hit_points_from_json, hit_points_to_json
from ai_rpg_world.persistence.json_parts import JsonUnion, JsonUnionMember, exact_fields, json_int, json_str

_STATE: JsonUnion[MonsterState] = JsonUnion(JsonUnionMember.fieldless("resting", Resting()))


@final
class MonsterCodec:
    kind = "monster"
    version = 1
    memento_type = MonsterMemento

    def to_json(self, memento: MonsterMemento) -> object:
        return {
            "monster_id": memento.monster_id.value,
            "spec": memento.spec.value,
            "spawn": memento.spawn.value,
            "number": memento.number.value,
            "hp": hit_points_to_json(memento.hp),
            "state": _STATE.to_json(memento.state),
        }

    def from_json(self, raw: object) -> MonsterMemento:
        fields = exact_fields(raw, ("monster_id", "spec", "spawn", "number", "hp", "state"))
        return MonsterMemento(
            monster_id=MonsterId(json_str(fields["monster_id"])),
            spec=MonsterSpecId(json_str(fields["spec"])),
            spawn=MonsterSpawnId(json_str(fields["spawn"])),
            number=MonsterNumber(json_int(fields["number"])),
            hp=hit_points_from_json(fields["hp"]),
            state=_STATE.from_json(fields["state"]),
        )
