from __future__ import annotations

from dataclasses import dataclass

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.application.names_for_people import text_naming_people
from ai_rpg_world.being.contract import Observation
from ai_rpg_world.being.domain.being_id import BeingId


@dataclass(frozen=True)
class PerceiveObservationCommand:
    being_id: BeingId
    observation: Observation


class PerceiveObservation:
    def __init__(self, scope: BeingScope) -> None:
        self._scope = scope

    def execute(self, command: PerceiveObservationCommand) -> None:
        self._scope.run(lambda session: self._execute(session, command))

    def _execute(self, session: BeingSession, command: PerceiveObservationCommand) -> None:
        memory = session.short_term_memories().get(command.being_id)
        # 呼び名は受け取ったときのものにする。あとで名前を知っても、そのとき知覚したとおりに覚えておくため
        memory.perceive(
            command.observation.with_people_named(text_naming_people),
            current_turn=session.memory_turns().current_turn(command.being_id),
        )
        session.short_term_memories().save(memory)


__all__ = ["PerceiveObservation", "PerceiveObservationCommand"]
