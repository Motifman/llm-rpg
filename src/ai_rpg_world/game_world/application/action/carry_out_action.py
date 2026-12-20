from __future__ import annotations

from typing import Protocol, TypeVar, final

from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused, ActionReply
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
from ai_rpg_world.game_world.domain.action.action_outcome_for_actor import ActionOutcomeForActor
from ai_rpg_world.game_world.domain.action.action_prerequisite_check import ActionPrecondition, ActionPrerequisiteCheck
from ai_rpg_world.game_world.domain.action.action_refusal import ActionRefusal, WorldStateRefusal
from ai_rpg_world.game_world.domain.action.actor_situation import ActorSituation
from ai_rpg_world.game_world.domain.action.refusal_code import RefusalCode
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates
from ai_rpg_world.game_world.domain.exception.action_exception import ActionRefusedException
from ai_rpg_world.game_world.domain.exception.game_world_exception import WorldRefusal
from ai_rpg_world.game_world.domain.people import TextAboutPeople
from ai_rpg_world.game_world.domain.perception.people_present import PeopleWhoWereThere
from ai_rpg_world.game_world.domain.person import Busy
from ai_rpg_world.game_world.domain.value_object import Ticks

_Attempt = TypeVar("_Attempt", bound=ActionAttempt)
_StepsAttempt = TypeVar("_StepsAttempt", bound=ActionAttempt, contravariant=True)


class ActionSteps(ActionPrecondition[_StepsAttempt], Protocol[_StepsAttempt]):
    def change_world(self, attempt: _StepsAttempt, facts: WorldFacts, world: WorldAggregates) -> Ticks: ...


@final
class CarryOutAction:
    def __init__(self, scope: CommandScope, design: WorldDesign) -> None:
        self._scope = scope
        self._design = design
        self._texts = design.refusal_texts
        self._joint_actions = design.joint_actions()
        self._check = ActionPrerequisiteCheck()

    def __call__(self, attempt: _Attempt, steps: ActionSteps[_Attempt]) -> ActionReply:
        aimed = attempt

        def carry_out(session: WorldSession) -> ActionDone:
            nonlocal aimed
            session.ending().admit_change()
            facts = session.facts()
            aimed = self._check.cleared(attempt, steps, facts, self._texts)
            done = self._carry_out_aimed(aimed, steps, session, facts)
            # 落ち着かせは別の確定なので、行為が締めた票や変えた段階の効果は、行為と同じ確定で当てる (#2534)
            self._design.take_effect_of_world_progress(session.facts(), session.aggregates())
            return done

        try:
            done = self._scope.run(carry_out)
        except ActionRefusedException as refused:
            return self._note_refusal(refused.refusal)
        except WorldRefusal as exception:
            code = RefusalCode.of(exception)
            text = self._texts.world_state_text(code, aimed.actor)
            return self._note_refusal(ActionRefusal(attempt=aimed, reason=WorldStateRefusal(code), text=text))
        return done

    def _carry_out_aimed(
        self, attempt: _Attempt, steps: ActionSteps[_Attempt], session: WorldSession, facts: WorldFacts
    ) -> ActionDone:
        now = facts.now()
        attempt = attempt.settled_in(self._design, facts)
        fixed = attempt.fixed_before_effect(self._design, facts)
        world = session.aggregates()
        busy_for = steps.change_world(attempt, facts, world)
        world.vitals(attempt.actor).start_acting(
            Busy(until=now + busy_for, doing=fixed.ongoing, exertion=attempt.exertion()), facts.rules().fatigue
        )
        session.latest_actions().note(attempt, fixed.situation, fixed.present, now)
        session.scenario_progress().note_joint_action_part_done(attempt, self._joint_actions, now)
        return ActionDone(attempt, ActionOutcomeForActor.of_done(attempt, self._design, fixed.situation, facts))

    def _note_refusal(self, refusal: ActionRefusal) -> ActionRefused:
        return self._scope.run(lambda session: self._note_failed_attempt(refusal, session))

    def _note_failed_attempt(self, refusal: ActionRefusal, session: WorldSession) -> ActionRefused:
        facts = session.facts()
        situation = ActorSituation.of(refusal.attempt, facts)
        session.latest_actions().note_failed_attempt(refusal, situation, facts.now())
        return ActionRefused(refusal, refusal.outcome_for_actor(self._design, situation))
