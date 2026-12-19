from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.declaration.group_decision_texts import GroupDecisionTexts
from ai_rpg_world.game_world.domain.declaration.progress import GroupDecisionDeclaration
from ai_rpg_world.game_world.domain.effect.effect import Effect
from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    GroupDecisionTextPlaceholderException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception.announcement_stimulus import AnnouncementStimulus
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick
from ai_rpg_world.game_world.domain.world_progress.group_decision import Ballot


@final
@dataclass(frozen=True)
class GroupDecisionRulesDeclaration:
    decision: GroupDecisionDeclaration
    voters: PeopleSelection
    choices: PeopleSelection
    when_decided: Effect
    when_undecided: Effect
    decided_announcement: TextWithUnassignedPeople
    undecided_announcement: TextWithUnassignedPeople

    def __post_init__(self) -> None:
        _refuse_unknown("when_decided", self.decided_announcement, {"tally", "chosen"})
        _refuse_unknown("when_undecided", self.undecided_announcement, {"tally"})

    def announced_when_decided(
        self,
        chosen: PersonId,
        ballots: frozenset[Ballot],
        texts: GroupDecisionTexts,
        audience: frozenset[PersonId],
        at: WorldTick,
    ) -> AnnouncementStimulus:
        return texts.result_announced(
            self.decided_announcement, {"chosen": chosen}, ballots, self.decision.reveals_ballots, audience, at
        )

    def announced_when_undecided(
        self, ballots: frozenset[Ballot], texts: GroupDecisionTexts, audience: frozenset[PersonId], at: WorldTick
    ) -> AnnouncementStimulus:
        return texts.result_announced(
            self.undecided_announcement, {}, ballots, self.decision.reveals_ballots, audience, at
        )


def _refuse_unknown(field: str, text: TextWithUnassignedPeople, allowed: set[str]) -> None:
    unknown = text.placeholders() - allowed
    if unknown:
        raise GroupDecisionTextPlaceholderException(
            f"{field}.announcement can only write {sorted(allowed)}, but writes {sorted(unknown)}"
        )
