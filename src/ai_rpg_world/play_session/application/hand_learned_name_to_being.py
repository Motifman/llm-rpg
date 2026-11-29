from __future__ import annotations

from typing import final

from ai_rpg_world.being.application.learn_name_of_acquaintance import (
    LearnNameOfAcquaintance,
    LearnNameOfAcquaintanceCommand,
)
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId
from ai_rpg_world.play_session.application.play_state_store import PlayScope


@final
class HandLearnedNameToBeing:
    def __init__(self, world: WorldId, scope: PlayScope, learn: LearnNameOfAcquaintance) -> None:
        self._world = world
        self._scope = scope
        self._learn = learn

    def learned_name(self, knower: PersonId, known: PersonId) -> None:
        learned = self._scope.run(
            lambda session: session.casts().get(self._world).name_learned(knower=knower, known=known)
        )
        self._learn.execute(
            LearnNameOfAcquaintanceCommand(
                being_id=learned.being_id, environment_name=learned.environment_name, name=learned.name
            )
        )
