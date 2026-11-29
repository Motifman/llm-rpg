from __future__ import annotations

from ai_rpg_world.game_world.domain.value_object import FlagId, PersonId, WorldId, WorldTick
from ai_rpg_world.persistence.json_parts import json_int, json_str


def world_id_from_json(raw: object) -> WorldId:
    return WorldId(json_str(raw))


def world_tick_from_json(raw: object) -> WorldTick:
    return WorldTick(json_int(raw))


def flag_id_from_json(raw: object) -> FlagId:
    return FlagId(json_str(raw))


def person_id_from_json(raw: object) -> PersonId:
    return PersonId(json_str(raw))
