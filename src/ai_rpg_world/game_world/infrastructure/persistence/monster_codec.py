from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.monster import (
    Chasing,
    Fleeing,
    Investigating,
    MonsterMemento,
    MonsterState,
    Resting,
    Returning,
    Searching,
)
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
    person_id_from_json,
    world_tick_from_json,
)
from ai_rpg_world.persistence.json_parts import (
    JsonUnion,
    JsonUnionMember,
    exact_fields,
    json_int,
    json_str,
    optional_from_json,
)


def _investigating_from_json(raw: object) -> Investigating:
    fields = exact_fields(raw, ("spot", "since"))
    return Investigating(spot=SpotId(json_str(fields["spot"])), since=world_tick_from_json(fields["since"]))


def _searching_from_json(raw: object) -> Searching:
    fields = exact_fields(raw, ("spot", "since"))
    return Searching(spot=SpotId(json_str(fields["spot"])), since=world_tick_from_json(fields["since"]))


def _chasing_to_json(state: Chasing) -> object:
    return {
        "prey": state.prey.value,
        "attacked_at": None if state.attacked_at is None else state.attacked_at.value,
        "following": None if state.following is None else state.following.value,
    }


def _chasing_from_json(raw: object) -> Chasing:
    fields = exact_fields(raw, ("prey", "attacked_at", "following"))
    return Chasing(
        prey=person_id_from_json(fields["prey"]),
        attacked_at=optional_from_json(fields["attacked_at"], world_tick_from_json),
        following=optional_from_json(fields["following"], lambda spot: SpotId(json_str(spot))),
    )


def _fleeing_from_json(raw: object) -> Fleeing:
    return Fleeing(threat=optional_from_json(exact_fields(raw, ("threat",))["threat"], person_id_from_json))


_STATE: JsonUnion[MonsterState] = JsonUnion(
    JsonUnionMember.fieldless("resting", Resting()),
    JsonUnionMember(
        "investigating",
        Investigating,
        lambda state: {"spot": state.spot.value, "since": state.since.value},
        _investigating_from_json,
    ),
    JsonUnionMember("chasing", Chasing, _chasing_to_json, _chasing_from_json),
    JsonUnionMember(
        "searching",
        Searching,
        lambda state: {"spot": state.spot.value, "since": state.since.value},
        _searching_from_json,
    ),
    JsonUnionMember.fieldless("returning", Returning()),
    JsonUnionMember(
        "fleeing",
        Fleeing,
        lambda state: {"threat": None if state.threat is None else state.threat.value},
        _fleeing_from_json,
    ),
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
