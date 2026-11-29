from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.domain.being_id import BeingId


@final
@dataclass(frozen=True)
class LearnNameOfAcquaintanceCommand:
    being_id: BeingId
    environment_name: str
    name: str


@final
class LearnNameOfAcquaintance:
    def __init__(self, scope: BeingScope) -> None:
        self._scope = scope

    def execute(self, command: LearnNameOfAcquaintanceCommand) -> None:
        self._scope.run(lambda session: self._execute(session, command))

    def _execute(self, session: BeingSession, command: LearnNameOfAcquaintanceCommand) -> None:
        acquaintances = session.acquaintances()
        roster = acquaintances.get(command.being_id)
        roster.hear_name_of(
            environment_name=command.environment_name,
            name=command.name,
            turn=session.memory_turns().current_turn(command.being_id),
        )
        acquaintances.save(roster)
