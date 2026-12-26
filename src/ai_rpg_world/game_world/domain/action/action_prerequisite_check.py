from __future__ import annotations

from typing import Protocol, TypeVar, final

from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
from ai_rpg_world.game_world.domain.action.action_refusal import ActionRefusal, PreconditionRefusal
from ai_rpg_world.game_world.domain.action.available_actions import (
    AvailableAction,
    Doable,
    HiddenAction,
    NotInThisStage,
    NotNow,
    NotYet,
)
from ai_rpg_world.game_world.domain.action.built_in_attempts import GroupDecisionBallotAttempt
from ai_rpg_world.game_world.domain.action.common_rule_refusal import (
    ActorCannotAct,
    Busy,
    CommonRuleRefusal,
    NoOneFoundInTheDark,
    NotAllowedInThisStage,
    TooTired,
)
from ai_rpg_world.game_world.domain.action.refusal_code import RefusalCode
from ai_rpg_world.game_world.domain.condition.condition import FailureReason, HiddenFailure
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.refusal_texts import RefusalTexts
from ai_rpg_world.game_world.domain.declaration.verb.action_texts import ActionTexts
from ai_rpg_world.game_world.domain.exception.action_exception import ActionRefusedException
from ai_rpg_world.game_world.domain.perception.ongoing_activity import OngoingActivity
from ai_rpg_world.game_world.domain.whereabouts import DepartedPerson, PersonBody, PersonOccupant

_Attempt = TypeVar("_Attempt", bound=ActionAttempt)
_CheckedAttempt = TypeVar("_CheckedAttempt", bound=ActionAttempt, contravariant=True)


class ActionPrecondition(Protocol[_CheckedAttempt]):
    def unmet_precondition(
        self, attempt: _CheckedAttempt, facts: WorldFacts
    ) -> FailureReason | HiddenFailure | None: ...


@final
class CommonRulesOnly:
    def unmet_precondition(self, attempt: ActionAttempt, facts: WorldFacts) -> FailureReason | HiddenFailure | None:
        return None


class ActionPrerequisiteCheck:
    def __init__(self, action_texts: ActionTexts) -> None:
        self._action_texts = action_texts

    def cleared(
        self,
        attempt: _Attempt,
        precondition: ActionPrecondition[_Attempt],
        facts: WorldFacts,
        refusal_texts: RefusalTexts,
    ) -> _Attempt:
        refusal = self.refusal(attempt, facts, refusal_texts)
        if refusal is not None:
            raise ActionRefusedException(refusal)
        aimed = attempt.aimed_in(facts)
        if isinstance(aimed, NoOneFoundInTheDark):
            raise ActionRefusedException(
                ActionRefusal(attempt=attempt, reason=aimed, text=refusal_texts.common_rule_text(aimed, attempt.actor))
            )
        failure = precondition.unmet_precondition(aimed, facts)
        if failure is not None:
            text = refusal_texts.precondition_text(failure, aimed.actor)
            raise ActionRefusedException(ActionRefusal(attempt=aimed, reason=PreconditionRefusal(failure), text=text))
        return aimed

    def offered(
        self,
        attempt: _Attempt,
        precondition: ActionPrecondition[_Attempt],
        facts: WorldFacts,
        refusal_texts: RefusalTexts,
    ) -> tuple[AvailableAction | HiddenAction, ...]:
        failure = precondition.unmet_precondition(attempt, facts)
        if (
            isinstance(failure, FailureReason)
            and self.refusal(attempt, facts, refusal_texts) is None
            and self._opens_with_time(attempt, precondition, facts)
        ):
            return (AvailableAction(attempt=attempt, standing=NotYet()),)
        # 条件で切り替わる操作 (開ける / 閉じる) は、条件を満たさないあいだ、ほかに断る理由があっても候補から伏せる
        if attempt.hidden_while_unmet() and isinstance(failure, FailureReason):
            # 段階や手が離せないことで断るときは、伏せた操作の理由よりそちらが先に効く
            if self.refusal(attempt, facts, refusal_texts) is not None:
                return ()
            return (HiddenAction(attempt, refusal_texts.precondition_text(failure, attempt.actor)),)
        return (self._available(attempt, failure, facts, refusal_texts),)

    def _opens_with_time(
        self, attempt: _Attempt, precondition: ActionPrecondition[_Attempt], facts: WorldFacts
    ) -> bool:
        # 伏せた理由は「できる」と同じに扱う。印の有る無しで分けると、伏せた所属が漏れる
        return not isinstance(precondition.unmet_precondition(attempt, facts.as_if_waits_were_over()), FailureReason)

    def _available(
        self,
        attempt: _Attempt,
        failure: FailureReason | HiddenFailure | None,
        facts: WorldFacts,
        refusal_texts: RefusalTexts,
    ) -> AvailableAction:
        refusal = self.refusal(attempt, facts, refusal_texts)
        if refusal is not None:
            return AvailableAction(attempt=attempt, standing=_standing_of(refusal))
        # 伏せた理由まで「できない」に分けると、一覧の出る / 出ないの差から伏せた所属が漏れる。
        if isinstance(failure, FailureReason):
            return AvailableAction(
                attempt=attempt,
                standing=NotNow(refusal_texts.precondition_text(failure, attempt.actor)),
            )
        return AvailableAction(attempt=attempt, standing=Doable())

    def available_ballot(
        self, attempt: GroupDecisionBallotAttempt, facts: WorldFacts, refusal_texts: RefusalTexts
    ) -> AvailableAction | HiddenAction:
        refusal = self.refusal(attempt, facts, refusal_texts)
        standing = Doable() if refusal is None else _standing_of(refusal)
        if isinstance(standing, NotInThisStage):
            return AvailableAction(attempt=attempt, standing=standing)
        turned_down = attempt.refusal_by_decision(facts)
        if turned_down is None:
            return AvailableAction(attempt=attempt, standing=standing)
        # 手が空いても入れられない票なので、ほかに断る理由があっても並べない
        text = refusal_texts.world_state_text(RefusalCode.of(turned_down), attempt.actor)
        return HiddenAction(attempt, text, known_to_actor=True)

    def refusal(self, attempt: ActionAttempt, facts: WorldFacts, refusal_texts: RefusalTexts) -> ActionRefusal | None:
        reason = self._broken_rule(attempt, facts)
        if reason is None:
            return None
        return ActionRefusal(attempt=attempt, reason=reason, text=refusal_texts.common_rule_text(reason, attempt.actor))

    def _broken_rule(self, attempt: ActionAttempt, facts: WorldFacts) -> CommonRuleRefusal | None:
        actor = _acting_occupant(attempt, facts)
        if actor is None:
            return ActorCannotAct()
        not_in_this_stage = attempt.refusal_in(facts.world_stage().declaration_in(facts.nouns()))
        if not_in_this_stage is not None:
            return not_in_this_stage
        activity = OngoingActivity.of(attempt.actor, actor, facts, self._action_texts)
        if activity is not None and not attempt.can_start_while_busy():
            return Busy(activity.text)
        vitals = facts.vitals(attempt.actor)
        if attempt.exertion().is_too_tiring_for(vitals, facts.rules().fatigue):
            return TooTired()
        for requirement in attempt.copresence_requirements():
            refusal = requirement.refusal_for(actor, facts)
            if refusal is not None:
                return refusal
        return None


def _standing_of(refusal: ActionRefusal) -> NotNow | NotInThisStage:
    if isinstance(refusal.reason, NotAllowedInThisStage):
        return NotInThisStage()
    return NotNow(refusal.text)


def _acting_occupant(attempt: ActionAttempt, facts: WorldFacts) -> PersonOccupant | None:
    vitals = facts.vitals(attempt.actor)
    if vitals.acts_in_living_body(facts.outcomes().is_undecided(attempt.actor)):
        return PersonBody(attempt.actor)
    occupant = vitals.occupant_in_world(facts.rules().departed_persons_act)
    if occupant == DepartedPerson(attempt.actor) and attempt.actor_requirement().admits_departed():
        return occupant
    return None
