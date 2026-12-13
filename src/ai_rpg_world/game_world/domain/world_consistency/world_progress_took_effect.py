from __future__ import annotations

from collections.abc import Iterator
from typing import final

from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.progress.no_world_stages import NoWorldStages
from ai_rpg_world.game_world.domain.exception.world_consistency_exception import WorldInconsistentException


@final
class WorldProgressTookEffect:
    @staticmethod
    def require(facts: WorldFacts) -> None:
        gaps = tuple(WorldProgressTookEffect._gaps(facts))
        if gaps:
            raise WorldInconsistentException("; ".join(gaps))

    @staticmethod
    def _gaps(facts: WorldFacts) -> Iterator[str]:
        for declaration in facts.nouns().all_group_decisions():
            if facts.group_decision(declaration).has_result_awaiting_effect():
                yield f"{declaration.decision_id.value} is closed but its result has not taken effect"
        stage = facts.world_stage()
        if not isinstance(stage, NoWorldStages) and stage.has_changes_awaiting_effect():
            yield f"world stage {stage.current().value} is entered but its effects have not taken effect"
