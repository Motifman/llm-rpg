from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.declaration.status_effect_declaration import StatusEffectDeclaration
from ai_rpg_world.game_world.domain.value_object import StatusEffectType, WorldTick


@final
@dataclass(frozen=True)
class StatusEffect:
    declaration: StatusEffectDeclaration
    expires_at: WorldTick

    @property
    def kind(self) -> StatusEffectType:
        return self.declaration.status_effect_type

    def has_expired(self, now: WorldTick) -> bool:
        return now >= self.expires_at

    def outlasts(self, other: StatusEffect) -> bool:
        return self.expires_at > other.expires_at


@final
@dataclass(frozen=True)
class NoPreviousStatusEffect:
    pass


@final
@dataclass(frozen=True)
class StatusEffectMemento:
    kind: StatusEffectType
    expires_at: WorldTick
