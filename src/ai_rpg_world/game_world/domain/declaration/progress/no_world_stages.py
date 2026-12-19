from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.action.common_rule_refusal import NotAllowedInThisStage
from ai_rpg_world.game_world.domain.exception.condition_exception import NotDeclaredInThisWorldException
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.value_object import InteractionId, WorldStageId, WorldTick

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns


@final
@dataclass(frozen=True)
class NoWorldStages:
    def refusal_of(self, action: ActionKind) -> NotAllowedInThisStage | None:
        return None

    def refusal_of_interaction(self, kind: ActionKind, interaction: InteractionId) -> NotAllowedInThisStage | None:
        return None

    def refusal_of_every(self, actions: tuple[ActionKind, ...]) -> NotAllowedInThisStage | None:
        return None

    def declaration_in(self, nouns: DeclaredNouns) -> NoWorldStages:
        return self

    def is_declared(self) -> bool:
        return False

    def has_changes_awaiting_effect(self) -> bool:
        return False

    def current(self) -> WorldStageId:
        raise NotDeclaredInThisWorldException("this world declares no world stages")

    def entered_at(self) -> WorldTick:
        raise NotDeclaredInThisWorldException("this world declares no world stages")
