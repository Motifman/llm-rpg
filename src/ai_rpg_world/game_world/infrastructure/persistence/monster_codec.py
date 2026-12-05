from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.monster import (
    Chasing,
    Fleeing,
    Investigating,
    MonsterMemento,
    MonsterState,
    NotAttackedYet,
    NotFollowing,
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
    WorldTick,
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
    following = state.following
    return {"prey": state.prey.value, "following": following.value if isinstance(following, SpotId) else None}


def _chasing_from_json(raw: object) -> Chasing:
    fields = exact_fields(raw, ("prey", "following"))
    following = optional_from_json(fields["following"], lambda spot: SpotId(json_str(spot)))
    return Chasing(
        prey=person_id_from_json(fields["prey"]), following=NotFollowing() if following is None else following
    )


def _fleeing_from_json(raw: object) -> Fleeing:
    fields = exact_fields(raw, ("threat", "last_seen"))
    return Fleeing(threat=person_id_from_json(fields["threat"]), last_seen=world_tick_from_json(fields["last_seen"]))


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
        lambda state: {"threat": state.threat.value, "last_seen": state.last_seen.value},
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
            "last_attack": memento.last_attack.value if isinstance(memento.last_attack, WorldTick) else None,
        }

    def from_json(self, raw: object) -> MonsterMemento:
        fields = exact_fields(raw, ("monster_id", "spec", "spawn", "number", "hp", "state", "last_attack"))
        last_attack = optional_from_json(fields["last_attack"], world_tick_from_json)
        return MonsterMemento(
            monster_id=MonsterId(json_str(fields["monster_id"])),
            spec=MonsterSpecId(json_str(fields["spec"])),
            spawn=MonsterSpawnId(json_str(fields["spawn"])),
            number=MonsterNumber(json_int(fields["number"])),
            hp=hit_points_from_json(fields["hp"]),
            state=_STATE.from_json(fields["state"]),
            last_attack=NotAttackedYet() if last_attack is None else last_attack,
        )
