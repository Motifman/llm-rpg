from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.people import TextAboutPeople

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
    from ai_rpg_world.game_world.domain.action.actor_situation import ActorSituation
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
    """``noticed`` は、その行為について本人が知ったこと。行為の言い直しにすぎないときは何も知らない。"""

    noticed: TextAboutPeople | NothingNoticed
    summary: TextAboutPeople | UnsummarizedAction

    @classmethod
    def of_done(cls, attempt: ActionAttempt, design: WorldDesign, situation: ActorSituation) -> ActionOutcomeForActor:
        return cls(noticed=attempt.noticed_in(design, situation), summary=attempt.summary_in(design, situation))
