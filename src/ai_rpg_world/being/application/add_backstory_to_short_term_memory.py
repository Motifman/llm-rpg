"""書いたいきさつを、その Being の短期記憶に入れて保存する (#1824、design_decisions D1824-18)。"""

from __future__ import annotations

from dataclasses import dataclass, field

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.short_term_memory import Backstory


@dataclass(frozen=True)
class AddBackstoryToShortTermMemoryCommand:
    """``truncated`` は、書いたときに上限を超えて切り詰めた項目と切り詰める前の長さ。"""

    being_id: BeingId
    backstory: Backstory
    truncated: dict[str, int] = field(default_factory=dict)


class AddBackstoryToShortTermMemory:
    """同じか前の範囲までのいきさつは、短期記憶が ``ShortTermMemoryStaleBackstoryException`` で断り、何も保存しない。"""

    def __init__(self, scope: BeingScope) -> None:
        self._scope = scope

    def execute(self, command: AddBackstoryToShortTermMemoryCommand) -> None:
        self._scope.run(lambda session: self._execute(session, command))

    def _execute(self, session: BeingSession, command: AddBackstoryToShortTermMemoryCommand) -> None:
        memory = session.short_term_memories().get(command.being_id)
        memory.add_backstory(command.backstory, truncated=command.truncated)
        session.short_term_memories().save(memory)


__all__ = ["AddBackstoryToShortTermMemory", "AddBackstoryToShortTermMemoryCommand"]
