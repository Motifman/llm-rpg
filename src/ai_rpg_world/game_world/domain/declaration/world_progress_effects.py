from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.action.trigger import (
    GroupDecisionResult,
    GroupDecisionUnresolved,
    WorldStageChanged,
)
from ai_rpg_world.game_world.domain.declaration.verb import GroupDecisionRulesDeclaration, WorldStageEffectsDeclaration
from ai_rpg_world.game_world.domain.exception.game_world_exception import WorldRefusal
from ai_rpg_world.game_world.domain.exception.world_progress_exception import (
    WorldProgressEffectRefusedException,
    WorldProgressEffectsDidNotSettleException,
)
from ai_rpg_world.game_world.domain.value_object import GroupDecisionId, WorldStageId
from ai_rpg_world.game_world.domain.world_progress.group_decision import ChosenByVote, NoOneChosenByVote

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.effect.effect import Effect
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates


@final
class WorldProgressEffects:
    def __init__(
        self,
        group_decision_rules: Mapping[GroupDecisionId, GroupDecisionRulesDeclaration],
        world_stage_effects: Callable[[WorldStageId], WorldStageEffectsDeclaration],
    ) -> None:
        self._group_decision_rules = group_decision_rules
        self._world_stage_effects = world_stage_effects

    def take_effect(self, facts: WorldFacts, world: WorldAggregates) -> bool:
        # 結果の効果が段階を変え、段階の効果が票を締めることもあるので、当てるものが無くなるまで繰り返す
        round_limit = len(self._group_decision_rules) + len(facts.nouns().all_world_stages()) + 1
        took_effect = False
        for _ in range(round_limit):
            if not self._take_effect_once(facts, world):
                return took_effect
            took_effect = True
        raise WorldProgressEffectsDidNotSettleException(
            f"results of group decisions and world stage changes did not settle within {round_limit} rounds"
        )

    def _take_effect_once(self, facts: WorldFacts, world: WorldAggregates) -> bool:
        decided = self._take_effect_of_group_decisions(facts, world)
        changed = self._take_effect_of_world_stage_changes(facts, world)
        return decided or changed

    def _take_effect_of_group_decisions(self, facts: WorldFacts, world: WorldAggregates) -> bool:
        took_effect = False
        for rules in self._group_decision_rules.values():
            decision = world.group_decision(rules.decision)
            result = decision.result_awaiting_effect()
            if isinstance(result, ChosenByVote):
                decision.note_result_took_effect()
                _apply(
                    rules.when_decided,
                    f"when_decided of group decision {rules.decision.decision_id.value}",
                    facts,
                    world,
                    GroupDecisionResult(rules.decision, chosen=result.chosen),
                )
                took_effect = True
            elif isinstance(result, NoOneChosenByVote):
                decision.note_result_took_effect()
                _apply(
                    rules.when_undecided,
                    f"when_undecided of group decision {rules.decision.decision_id.value}",
                    facts,
                    world,
                    GroupDecisionUnresolved(rules.decision),
                )
                took_effect = True
        return took_effect

    def _take_effect_of_world_stage_changes(self, facts: WorldFacts, world: WorldAggregates) -> bool:
        if not facts.nouns().all_world_stages():
            return False
        stage = world.world_stage()
        changes = stage.changes_awaiting_effect()
        stage.note_changes_took_effect(changes)
        for change in changes:
            trigger = WorldStageChanged(before=change.before, after=change.after, at=change.at)
            _apply(
                self._world_stage_effects(change.before).when_left,
                f"when_left of world stage {change.before.value}",
                facts,
                world,
                trigger,
            )
            _apply(
                self._world_stage_effects(change.after).when_entered,
                f"when_entered of world stage {change.after.value}",
                facts,
                world,
                trigger,
            )
        return bool(changes)


def _apply(effect: Effect, which: str, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
    # 断りを行為の断りとして受け取られると、票を入れた人の行為ごと巻き戻る。作者の書き誤りなので run を止める
    try:
        effect.apply(facts, world, trigger)
    except WorldRefusal as refusal:
        raise WorldProgressEffectRefusedException(f"{which} was refused: {refusal.error_code}: {refusal}") from refusal
