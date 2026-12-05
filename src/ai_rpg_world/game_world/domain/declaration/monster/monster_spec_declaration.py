from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.exception.monster_declaration_exception import (
    MonsterAttackIntervalBelowOneException,
    MonsterDropCountBelowOneException,
)
from ai_rpg_world.game_world.domain.sound.loudness import Loudness
from ai_rpg_world.game_world.domain.value_object import (
    Count,
    Damage,
    DescriptionText,
    DisplayName,
    HitPoints,
    ItemSpecId,
    MonsterSpecId,
    Probability,
    Rate,
    Ticks,
)


@final
@dataclass(frozen=True)
class MonsterAttack:
    damage: Damage
    every: Ticks

    def __post_init__(self) -> None:
        if self.every.value < 1:
            raise MonsterAttackIntervalBelowOneException(f"MonsterAttack.every must be >= 1, got {self.every.value}")


@final
@dataclass(frozen=True)
class MonsterSenses:
    sees_in_dark: bool
    hears_from: Loudness


@final
@dataclass(frozen=True)
class Hostile:
    pass


@final
@dataclass(frozen=True)
class Territorial:
    pass


@final
@dataclass(frozen=True)
class Retaliating:
    pass


@final
@dataclass(frozen=True)
class Timid:
    pass


Temperament = Hostile | Territorial | Retaliating | Timid


@final
@dataclass(frozen=True)
class NeverFlees:
    pass


@final
@dataclass(frozen=True)
class MonsterDrop:
    item_spec: ItemSpecId
    count: Count
    chance: Probability

    def __post_init__(self) -> None:
        if self.count.value < 1:
            raise MonsterDropCountBelowOneException(f"MonsterDrop.count must be >= 1, got {self.count.value}")


@final
@dataclass(frozen=True)
class MonsterSpecDeclaration:
    monster_spec_id: MonsterSpecId
    name: DisplayName
    description: DescriptionText
    max_hp: HitPoints
    attack: MonsterAttack
    senses: MonsterSenses
    temperament: Temperament
    flees_below: Rate | NeverFlees
    gives_up_after: Ticks
    wander_chance: Probability
    drops: tuple[MonsterDrop, ...]
