from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.condition.random_source import RandomSource
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.monster import MonsterSenses
from ai_rpg_world.game_world.domain.lighting import Lighting, LightingConditions
from ai_rpg_world.game_world.domain.monster.monster_state import MonsterWays
from ai_rpg_world.game_world.domain.sound import HeardSound, NoMonsterListening, SoundsThisTick
from ai_rpg_world.game_world.domain.value_object import MonsterId, PersonId, SpotId
from ai_rpg_world.game_world.domain.whereabouts import PersonLeaving


@final
class WhatMonstersSenseInWorld:
    def __init__(
        self,
        facts: WorldFacts,
        sounds: SoundsThisTick | NoMonsterListening,
        leaving: tuple[PersonLeaving, ...],
        ways: MonsterWays,
    ) -> None:
        self._facts = facts
        self._sounds = sounds
        self._leaving = leaving
        self._ways = ways
        self._lighting: dict[SpotId, Lighting] = {}

    def heard_at(self, spot: SpotId, senses: MonsterSenses, listener: MonsterId) -> tuple[HeardSound, ...]:
        return self._sounds.heard_at(spot, self._facts.rules().hearing.level_of(senses.hears_from), listener)

    def standing_people_seen_at(self, spot: SpotId, senses: MonsterSenses) -> tuple[PersonId, ...]:
        if not senses.sees_people_in(self._lighting_at(spot)):
            return ()
        people = (
            person
            for occupant in self._facts.whereabouts().occupants_at(self._facts.nouns().spot_of(spot))
            for person in occupant.people_seen_by_monsters()
        )
        # 居場所は保存の形が集合なので、読み直すたびに並びが変わる。獣が誰を選ぶかが並びに左右されないよう名前で並べる (#2429)
        return tuple(
            sorted(
                (
                    person
                    for person in people
                    if not self._facts.vitals(person).is_down() and not self._facts.vitals(person).is_dead()
                ),
                key=lambda person: person.value,
            )
        )

    def seen_leaving(self, spot: SpotId, senses: MonsterSenses) -> tuple[PersonLeaving, ...]:
        if not senses.sees_people_in(self._lighting_at(spot)):
            return ()
        return tuple(
            sorted(
                (leaving for leaving in self._leaving if leaving.left == spot),
                key=lambda leaving: leaving.person.value,
            )
        )

    def ways(self) -> MonsterWays:
        return self._ways

    def random(self) -> RandomSource:
        return self._facts.random()

    def _lighting_at(self, spot: SpotId) -> Lighting:
        if spot not in self._lighting:
            self._lighting[spot] = LightingConditions.at(self._facts.nouns().spot_of(spot), self._facts).lighting()
        return self._lighting[spot]
