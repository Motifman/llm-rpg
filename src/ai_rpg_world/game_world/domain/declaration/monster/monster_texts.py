from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.exception.monster_exception import MonsterHealthTiersException
from ai_rpg_world.game_world.domain.value_object import DescriptionText, HitPoints, Rate

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.monster.monster_state import MonsterState


@final
@dataclass(frozen=True)
class MonsterHealthTier:
    at_least: Rate
    text: DescriptionText


@final
@dataclass(frozen=True)
class MonsterHealthTexts:
    tiers: tuple[MonsterHealthTier, ...]

    def __post_init__(self) -> None:
        bounds = [tier.at_least.value for tier in self.tiers]
        if not bounds or bounds[-1] != 0.0:
            raise MonsterHealthTiersException(f"MonsterHealthTexts must end at 0, got {bounds}")
        if any(higher <= lower for higher, lower in pairwise(bounds)):
            raise MonsterHealthTiersException(f"MonsterHealthTexts must fall strictly, got {bounds}")

    def text_of(self, hp: HitPoints) -> DescriptionText:
        return next(tier.text for tier in self.tiers if hp.current >= tier.at_least.value * hp.maximum)


@final
@dataclass(frozen=True)
class MonsterDoingTexts:
    resting: DescriptionText
    investigating: DescriptionText
    chasing: DescriptionText
    searching: DescriptionText
    returning: DescriptionText
    fleeing: DescriptionText

    def text_of(self, state: MonsterState) -> DescriptionText:
        return state.doing_in(self)
