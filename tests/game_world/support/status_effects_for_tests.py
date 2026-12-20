from __future__ import annotations

from ai_rpg_world.game_world.domain.declaration.status_effect_declaration import StatusEffectDeclaration
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.person import StatusEffect
from ai_rpg_world.game_world.domain.value_object import Damage, DisplayName, StatusEffectType, WorldTick


def status_effect_declaration(
    name: str, damage_per_tick: int = 1, seen_as: str | None = None
) -> StatusEffectDeclaration:
    return StatusEffectDeclaration(
        status_effect_type=StatusEffectType(name),
        name=DisplayName(f"{name} の名前"),
        damage_per_tick=Damage(damage_per_tick),
        feels=TextWithUnassignedPeople(f"{name} で痛む。"),
        began_text=TextWithUnassignedPeople(f"{name} が始まった。"),
        ended_text=TextWithUnassignedPeople(f"{name} が終わった。"),
        seen_as=None if seen_as is None else TextWithUnassignedPeople(seen_as),
    )


def status_effect(name: str, expires_at: int, damage_per_tick: int = 1, seen_as: str | None = None) -> StatusEffect:
    return StatusEffect(status_effect_declaration(name, damage_per_tick, seen_as), expires_at=WorldTick(expires_at))
