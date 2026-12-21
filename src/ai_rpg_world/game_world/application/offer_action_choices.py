from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.being.contract import ActionChoices
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.list_available_actions import ListAvailableActions
from ai_rpg_world.game_world.domain.action.choice_wording import ChoiceWording
from ai_rpg_world.game_world.domain.action.offers_of_one_turn import OffersOfOneTurn
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.value_object import PersonId


@final
@dataclass(frozen=True)
class OfferActionChoicesCommand:
    person: PersonId


@final
class OfferActionChoices:
    def __init__(self, scope: CommandScope, design: WorldDesign) -> None:
        self._scope = scope
        self._design = design
        self._list = ListAvailableActions(scope, design)

    def __call__(self, command: OfferActionChoicesCommand) -> ActionChoices:
        return self._scope.read(lambda facts: self._offer(facts, command.person))

    def _offer(self, facts: WorldFacts, person: PersonId) -> ActionChoices:
        wording = ChoiceWording.for_person(person, facts, self._design)
        available = self._list.available_in(facts, person)
        return OffersOfOneTurn.of(available, wording).as_action_choices()
