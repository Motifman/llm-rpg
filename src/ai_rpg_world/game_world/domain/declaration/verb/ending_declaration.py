from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.condition.condition import Condition
from ai_rpg_world.game_world.domain.condition.settling_occasion import SettlingOccasion
from ai_rpg_world.game_world.domain.declaration.rule_placement import RulePlacement
from ai_rpg_world.game_world.domain.design_flaw import DesignLocation

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.declaration.briefing_headings import BriefingHeadings
    from ai_rpg_world.game_world.domain.declaration.world_design_review import WorldDesignReview


@final
@dataclass(frozen=True)
class EndingDeclaration:
    ends_when: Condition

    def has_deadline(self) -> bool:
        return self.ends_when.requirements().reads_world_tick

    def reached(self, facts: WorldFacts, occasion: SettlingOccasion, trigger: Trigger) -> bool:
        return occasion.checks(self.ends_when) and self.ends_when.holds(facts, trigger)

    def reviewed_by(self, review: WorldDesignReview) -> None:
        review.condition(RulePlacement.in_world(DesignLocation("ending", "ending", "ends_when")), self.ends_when)

    def objective_rule(self, headings: BriefingHeadings) -> str:
        return headings.victory_rule


@final
@dataclass(frozen=True)
class NoEnding:
    def has_deadline(self) -> bool:
        return False

    def reached(self, facts: WorldFacts, occasion: SettlingOccasion, trigger: Trigger) -> bool:
        return False

    def reviewed_by(self, review: WorldDesignReview) -> None:
        return None

    def objective_rule(self, headings: BriefingHeadings) -> str:
        return headings.no_victory_rule


WorldEndingDeclaration = EndingDeclaration | NoEnding
