"""Being のターンを終わらせる。短期記憶が、範囲が埋まったか、いきさつが遅れているか、上限に届いたかを見る (#1824、design_decisions D1824-21)。"""

from __future__ import annotations

from dataclasses import dataclass

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.domain.being_id import BeingId


@dataclass(frozen=True)
class EndBeingTurnCommand:
    being_id: BeingId


class EndBeingTurn:
    """起きたことは短期記憶がドメインイベントとしてため、範囲を確定したあとに配り手に渡る。"""

    def __init__(self, scope: BeingScope) -> None:
        self._scope = scope

    def execute(self, command: EndBeingTurnCommand) -> None:
        self._scope.run(lambda session: self._execute(session, command))

    def _execute(self, session: BeingSession, command: EndBeingTurnCommand) -> None:
        memory = session.short_term_memories().get(command.being_id)
        memory.end_turn(turn=session.memory_turns().current_turn(command.being_id))
        session.short_term_memories().save(memory)


__all__ = ["EndBeingTurn", "EndBeingTurnCommand"]
