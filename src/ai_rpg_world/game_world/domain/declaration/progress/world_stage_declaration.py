from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.action.common_rule_refusal import NotAllowedInThisStage
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.value_object import InteractionId, WorldStageId


@final
@dataclass(frozen=True)
class AllActionsAllowed:
    def refusal_of(self, action: ActionKind) -> NotAllowedInThisStage | None:
        return None

    def refusal_of_interaction(self, kind: ActionKind, interaction: InteractionId) -> NotAllowedInThisStage | None:
        return None


@final
@dataclass(frozen=True)
class ListedActionsAllowed:
    actions: frozenset[ActionKind | InteractionId]
    told_when_not_allowed: TextWithUnassignedPeople

    def refusal_of(self, action: ActionKind) -> NotAllowedInThisStage | None:
        if action in self.actions:
            return None
        return NotAllowedInThisStage(self.told_when_not_allowed)

    def refusal_of_interaction(self, kind: ActionKind, interaction: InteractionId) -> NotAllowedInThisStage | None:
        if kind in self.actions or interaction in self.actions:
            return None
        return NotAllowedInThisStage(self.told_when_not_allowed)


@final
@dataclass(frozen=True)
class WorldStageDeclaration:
    stage_id: WorldStageId
    allowed_actions: ListedActionsAllowed | AllActionsAllowed

    def refusal_of(self, action: ActionKind) -> NotAllowedInThisStage | None:
        return self.allowed_actions.refusal_of(action)

    def refusal_of_interaction(self, kind: ActionKind, interaction: InteractionId) -> NotAllowedInThisStage | None:
        return self.allowed_actions.refusal_of_interaction(kind, interaction)

    def refusal_of_every(self, actions: tuple[ActionKind, ...]) -> NotAllowedInThisStage | None:
        refusals = [self.refusal_of(action) for action in actions]
        if not refusals or None in refusals:
            return None
        return refusals[0]

    def is_declared(self) -> bool:
        return True
