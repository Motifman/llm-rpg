from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.leaf_condition import LeafCondition
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import Anyone, Subject
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.value_object import InteractionId, Ticks, WorldTick

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.world_records.latest_actions import NeverDone


@final
@dataclass(frozen=True)
class SinceLastDone:
    def waiting_since(self, last_done: WorldTick | NeverDone, facts: WorldFacts) -> WorldTick | NeverDone:
        return last_done

    def requirements(self) -> Requirements:
        return Requirements.nothing()


@final
@dataclass(frozen=True)
class SinceWorldStageEntered:
    def waiting_since(self, last_done: WorldTick | NeverDone, facts: WorldFacts) -> WorldTick | NeverDone:
        return last_done.later_of(facts.world_stage().entered_at())

    def requirements(self) -> Requirements:
        return replace(Requirements.nothing(), reads_world_stage=True)


@final
@dataclass(frozen=True)
class TicksSinceLastActionAtLeastCondition(LeafCondition):
    who: Subject | Anyone
    action: ActionKind | InteractionId
    ticks: Ticks
    since: SinceLastDone | SinceWorldStageEntered
    failure_text: TextWithUnassignedPeople | NoText

    def holds(self, facts: WorldFacts, trigger: Trigger) -> bool:
        last_done = facts.latest_actions().last_done_at(self.who.person_in(trigger), self.action)
        return self.since.waiting_since(last_done, facts).has_passed(facts.ticks_to_wait(self.ticks), facts.now())

    def _requirements_besides_text(self) -> Requirements:
        return self.who.requirements().combined_with(self.since.requirements())
