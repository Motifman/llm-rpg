from __future__ import annotations

from collections.abc import Mapping
from typing import final

from ai_rpg_world.game_world.domain.condition.random_source import RandomSource
from ai_rpg_world.game_world.domain.declaration.monster import MonsterSenses
from ai_rpg_world.game_world.domain.monster import MonsterWays
from ai_rpg_world.game_world.domain.sound import HeardSound, SoundsThisTick
from ai_rpg_world.game_world.domain.value_object import MonsterId, PersonId, SpotId, WorldId
from ai_rpg_world.game_world.domain.whereabouts import PersonLeaving
from tests.game_world.support.world_in_memory import FractionsInOrder
from tests.game_world.support.world_rules_for_tests import world_rules_for_tests


@final
class MonsterSensesForTests:
    """獣が感じる世界の代わり。場所ごとに見える立っている人と、出ていく人を決めて渡す。明るさは見えるものとする。"""

    def __init__(
        self,
        ways: MonsterWays,
        sounds: SoundsThisTick | None = None,
        standing: Mapping[SpotId, tuple[PersonId, ...]] | None = None,
        leaving: tuple[PersonLeaving, ...] = (),
        fractions: tuple[float, ...] = (),
    ) -> None:
        self._ways = ways
        self._sounds = sounds or SoundsThisTick.start(WorldId("w"))
        self._standing = dict(standing or {})
        self._leaving = leaving
        self._random = FractionsInOrder(fractions)

    def heard_at(self, spot: SpotId, senses: MonsterSenses, listener: MonsterId) -> tuple[HeardSound, ...]:
        return self._sounds.heard_at(spot, world_rules_for_tests().hearing.level_of(senses.hears_from), listener)

    def standing_people_seen_at(self, spot: SpotId, senses: MonsterSenses) -> tuple[PersonId, ...]:
        return self._standing.get(spot, ())

    def seen_leaving(self, spot: SpotId, senses: MonsterSenses) -> tuple[PersonLeaving, ...]:
        return tuple(leaving for leaving in self._leaving if leaving.left == spot)

    def ways(self) -> MonsterWays:
        return self._ways

    def random(self) -> RandomSource:
        return self._random
