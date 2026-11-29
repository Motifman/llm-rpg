from __future__ import annotations

from typing import final

from ai_rpg_world.being.application.perceive_observation import PerceiveObservation, PerceiveObservationCommand
from ai_rpg_world.eventing import EventHandler
from ai_rpg_world.play_session.application.play_state_store import PlayScope
from ai_rpg_world.play_session.domain.turn_rounds import ObservationPassedOnEvent


@final
class PassObservationToBeingHandler(EventHandler[ObservationPassedOnEvent]):
    def __init__(self, scope: PlayScope, perceive: PerceiveObservation) -> None:
        self._scope = scope
        self._perceive = perceive

    def handle(self, event: ObservationPassedOnEvent) -> None:
        being_id = self._scope.run(lambda session: session.casts().get(event.world).being_of(event.person))
        self._perceive.execute(PerceiveObservationCommand(being_id=being_id, observation=event.observation))
