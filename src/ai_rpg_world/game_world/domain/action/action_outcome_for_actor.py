from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.people import TextAboutPeople

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
    from ai_rpg_world.game_world.domain.action.actor_situation import ActorSituation
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign


@final
@dataclass(frozen=True)
class UnsummarizedAction:
    pass


@final
@dataclass(frozen=True)
class NothingNoticed:
    pass


@final
@dataclass(frozen=True)
class ActionOutcomeForActor:
    noticed: TextAboutPeople | NothingNoticed
    summary: TextAboutPeople | UnsummarizedAction

    @classmethod
    def of_done(
        cls, attempt: ActionAttempt, design: WorldDesign, situation: ActorSituation, facts: WorldFacts
    ) -> ActionOutcomeForActor:
        return cls(noticed=attempt.noticed_in(design, situation, facts), summary=attempt.summary_in(design, situation))

    def summary_texts(self) -> tuple[TextAboutPeople, ...]:
        return () if isinstance(self.summary, UnsummarizedAction) else (self.summary,)
