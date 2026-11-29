from __future__ import annotations

from typing import final

from ai_rpg_world.being.contract import Observation
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId
from ai_rpg_world.play_session.application.play_state_store import PlayScope


@final
class HandObservationToBeing:
    def __init__(self, world: WorldId, scope: PlayScope) -> None:
        self._world = world
        self._scope = scope

    def receive(self, person: PersonId, observation: Observation) -> None:
        self._scope.run(lambda session: session.turn_rounds().get(self._world).notice_observation(person, observation))
