from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
from ai_rpg_world.game_world.domain.action.action_outcome_for_actor import ActionOutcomeForActor, UnsummarizedAction
from ai_rpg_world.game_world.domain.action.actor_situation import ActorSituation
from ai_rpg_world.game_world.domain.action.common_rule_refusal import CommonRuleRefusal
from ai_rpg_world.game_world.domain.action.refusal_code import RefusalCode
from ai_rpg_world.game_world.domain.condition.condition import FailureReason, HiddenFailure
from ai_rpg_world.game_world.domain.exception.world_progress_exception import WorldAlreadyEndedException
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import TextAboutPeople
from ai_rpg_world.game_world.domain.perception import Background, BodilyStimulus, Stimulus
from ai_rpg_world.game_world.domain.value_object import ItemSpecId, SpotId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import NotAtSpot, PersonOccupant

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign


@final
@dataclass(frozen=True)
class PreconditionRefusal:
    failure: FailureReason | HiddenFailure


@final
@dataclass(frozen=True)
class WorldStateRefusal:
    code: RefusalCode


_WORLD_ALREADY_ENDED = WorldStateRefusal(RefusalCode(WorldAlreadyEndedException.error_code))
_PRECONDITION_NOT_MET = "PRECONDITION"


@final
@dataclass(frozen=True)
class ActionRefusal:
    attempt: ActionAttempt
    reason: CommonRuleRefusal | PreconditionRefusal | WorldStateRefusal
    text: TextAboutPeople

    def leaves_a_record(self) -> bool:
        # 終わった世界は、断られた試みの記録も含めて変えない
        return self.reason != _WORLD_ALREADY_ENDED

    def reason_code(self) -> str:
        if isinstance(self.reason, PreconditionRefusal):
            return _PRECONDITION_NOT_MET
        if isinstance(self.reason, WorldStateRefusal):
            return self.reason.code.value
        return self.reason.kind().value

    def outcome_for_actor(self, design: WorldDesign, situation: ActorSituation) -> ActionOutcomeForActor:
        # 断られる前に使い切られた品物は名前を引けないので、要約を出さない
        summary = (
            self.attempt.refused_summary_in(design, situation)
            if situation.knows_every_item_of(self.attempt)
            else UnsummarizedAction()
        )
        return ActionOutcomeForActor(noticed=self.text, summary=summary)

    def stimuli_at(
        self,
        design: WorldDesign,
        item_specs: Mapping[ItemInstanceId, ItemSpecId],
        where: SpotId | NotAtSpot,
        actor: PersonOccupant,
        at: WorldTick,
    ) -> tuple[Stimulus, ...]:
        # 共通の規則で断られたときは、周りから見て何も起きていない (use_cases.md)。
        if not isinstance(self.reason, (PreconditionRefusal, WorldStateRefusal)):
            return ()
        situation = ActorSituation(at_spot=where, actor_as=actor, item_specs=item_specs)
        return self.attempt.witnessed_in(design, situation).failure_stimuli_at(where, actor, at)
