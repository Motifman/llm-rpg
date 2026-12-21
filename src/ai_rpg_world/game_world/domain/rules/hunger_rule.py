from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ai_rpg_world.game_world.domain.exception.rules_exception import HungerNotDeclaredException
from ai_rpg_world.game_world.domain.rules._level_ladder import require_level_ladder, require_level_name
from ai_rpg_world.game_world.domain.value_object import Damage, HungerAmount, WorldTick

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.surroundings_texts import SceneTexts
    from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
    from ai_rpg_world.game_world.domain.person import PersonVitals


@dataclass(frozen=True)
class HungerLevelName:
    value: str

    def __post_init__(self) -> None:
        require_level_name("HungerLevelName", self.value)


@dataclass(frozen=True)
class HungerLevel:
    starts_at: HungerAmount
    name: HungerLevelName


@dataclass(frozen=True)
class NoStarvationDamage:
    pass


@dataclass(frozen=True)
class HungerRule:
    per_tick: HungerAmount
    limit: HungerAmount
    starvation_damage: Damage | NoStarvationDamage
    levels: tuple[HungerLevel, ...]

    def __post_init__(self) -> None:
        require_level_ladder(
            "HungerRule",
            [level.starts_at.value for level in self.levels],
            [level.name.value for level in self.levels],
            self.limit.value,
        )

    def level_of(self, amount: HungerAmount) -> HungerLevel:
        return next(level for level in reversed(self.levels) if level.starts_at <= amount)

    def is_declared(self) -> bool:
        return True

    def grow_in(self, vitals: PersonVitals, now: WorldTick, happened: WhereItHappened) -> None:
        vitals.grow_hungry(now, self, happened)

    def satisfy_in(self, vitals: PersonVitals, amount: HungerAmount) -> None:
        vitals.satisfy_hunger(amount, self)

    def lines_of(self, amount: HungerAmount, change: str, wording: SceneTexts) -> tuple[str, ...]:
        return (
            wording.hunger.format(
                tier=wording.need_tiers.name_of(amount.value, self.limit.value).text,
                amount=amount.value,
                limit=self.limit.value,
                change=change,
            ),
        )


@dataclass(frozen=True)
class NoHunger:
    def is_declared(self) -> bool:
        return False

    def grow_in(self, vitals: PersonVitals, now: WorldTick, happened: WhereItHappened) -> None:
        pass

    def satisfy_in(self, vitals: PersonVitals, amount: HungerAmount) -> None:
        raise HungerNotDeclaredException(f"this world declares no hunger, yet {vitals.person.value} was fed")

    def lines_of(self, amount: HungerAmount, change: str, wording: SceneTexts) -> tuple[str, ...]:
        return ()
