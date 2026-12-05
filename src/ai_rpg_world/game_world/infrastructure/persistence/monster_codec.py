from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.monster import Investigating, MonsterMemento, MonsterState, Resting, Returning
from ai_rpg_world.game_world.domain.value_object import (
    MonsterId,
    MonsterNumber,
    MonsterSpawnId,
    MonsterSpecId,
    SpotId,
)
from ai_rpg_world.game_world.infrastructure.persistence.json_parts import (
    hit_points_from_json,
    hit_points_to_json,
    world_tick_from_json,
)
from ai_rpg_world.persistence.json_parts import JsonUnion, JsonUnionMember, exact_fields, json_int, json_str


def _investigating_from_json(raw: object) -> Investigating:
    fields = exact_fields(raw, ("spot", "since"))
    return Investigating(spot=SpotId(json_str(fields["spot"])), since=world_tick_from_json(fields["since"]))


_STATE: JsonUnion[MonsterState] = JsonUnion(
    JsonUnionMember.fieldless("resting", Resting()),
    JsonUnionMember(
        "investigating",
        Investigating,
        lambda state: {"spot": state.spot.value, "since": state.since.value},
        _investigating_from_json,
    ),
    JsonUnionMember.fieldless("returning", Returning()),
)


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
