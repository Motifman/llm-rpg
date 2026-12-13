from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.person.life_state import LifeState
from ai_rpg_world.game_world.domain.value_object import PersonId

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates


@final
class WorldCatchesUpWithDeaths:
    @staticmethod
    def catch_up(life_states: Mapping[PersonId, LifeState], facts: WorldFacts, world: WorldAggregates) -> None:
        # 終わりの判定・作者の反応・知覚の受け口・票の締めは、死んだのと同じ確定で世界を読むので、ハンドラでは間に合わない (D2512、D2531、D2527)
        departed_persons_act = facts.rules().departed_persons_act
        for person, life_state in life_states.items():
            world.outcomes().decide_if_dead(person, life_state)
            world.whereabouts().place_departed_if_dead(person, life_state, departed_persons_act)
        for declaration in facts.nouns().all_group_decisions():
            world.group_decision(declaration).withdraw_people(life_states)
