from __future__ import annotations

from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.memory_turn import MemoryTurn, MemoryTurnMemento
from ai_rpg_world.being.domain.memory_turn_clock import MemoryTurnClock


def _require_being_id(being_id: object) -> BeingId:
    if not isinstance(being_id, BeingId):
        raise TypeError("being_id must be BeingId")
    return being_id


class InMemoryMemoryTurnClock(MemoryTurnClock):
    """Being ごとの ``MemoryTurn`` を memento で持つ。集約を持ち続けると、写しを渡さない書き換えが残るため。"""

    def __init__(self) -> None:
        self._turns: dict[BeingId, MemoryTurnMemento] = {}

    def current_turn(self, being_id: BeingId) -> int:
        return self._get(being_id).turn

    def advance_turn(self, being_id: BeingId) -> int:
        turn = self._get(being_id)
        turn.advance()
        self._put(turn)
        return turn.turn

    def separate_turns_on_leaving(self, being_id: BeingId, *, written_in_episodes_until: int | None) -> None:
        turn = self._get(being_id)
        turn.separate_on_leaving(written_in_episodes_until=written_in_episodes_until)
        self._put(turn)

    def replace_all_by_being(self, being_id: BeingId, *, turn: int) -> None:
        self._put(MemoryTurn(_require_being_id(being_id), turn))

    def _get(self, being_id: BeingId) -> MemoryTurn:
        stored = self._turns.get(_require_being_id(being_id))
        return MemoryTurn.start(being_id) if stored is None else MemoryTurn.from_memento(stored)

    def _put(self, turn: MemoryTurn) -> None:
        if turn.turn == 0:
            self._turns.pop(turn.being_id, None)
        else:
            self._turns[turn.being_id] = turn.memento()


__all__ = ["InMemoryMemoryTurnClock"]
