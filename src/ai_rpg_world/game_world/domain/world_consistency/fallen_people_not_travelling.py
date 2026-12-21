from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.exception.world_consistency_exception import WorldInconsistentException
from ai_rpg_world.game_world.domain.whereabouts.occupant import PersonBody


@final
class FallenPeopleNotTravelling:
    @staticmethod
    def require(facts: WorldFacts) -> None:
        travelling = [
            f"{person.value} has fallen but is still travelling"
            for person in facts.people()
            if not facts.vitals(person).can_act() and facts.whereabouts().is_travelling(PersonBody(person))
        ]
        if travelling:
            raise WorldInconsistentException("; ".join(travelling))
