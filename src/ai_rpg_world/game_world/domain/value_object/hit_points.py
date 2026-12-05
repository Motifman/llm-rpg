from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ai_rpg_world.game_world.domain.exception.game_world_exception import ValueOutOfRangeException
from ai_rpg_world.game_world.domain.value_object._checks import require_int_at_least
from ai_rpg_world.game_world.domain.value_object.damage import Damage
from ai_rpg_world.game_world.domain.value_object.heal_amount import HealAmount
from ai_rpg_world.game_world.domain.value_object.rate import Rate


@dataclass(frozen=True)
class HitPoints:
    current: int
    maximum: int

    def __post_init__(self) -> None:
        require_int_at_least("HitPoints.current", self.current, 0)
        require_int_at_least("HitPoints.maximum", self.maximum, 1)
        if self.current > self.maximum:
            raise ValueOutOfRangeException(f"HitPoints.current {self.current} exceeds maximum {self.maximum}")

    def is_below(self, rate: Rate) -> bool:
        # 0.07 * 100 が 7.000…1 になって境ちょうどを下回ったとしないよう、率は書かれた小数のまま掛ける (revive と同じ)
        return self.current < self.maximum * Fraction(str(rate.value))

    def damaged_by(self, damage: Damage) -> HitPoints:
        return HitPoints(current=max(0, self.current - damage.value), maximum=self.maximum)

    def healed_by(self, heal: HealAmount) -> HitPoints:
        return HitPoints(current=min(self.maximum, self.current + heal.value), maximum=self.maximum)
