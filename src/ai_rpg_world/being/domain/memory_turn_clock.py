"""Being の記憶のターン数。世界の tick ではなく本人の歩みで進み、環境を跨いでも続く。"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ai_rpg_world.being.domain.being_id import BeingId


class MemoryTurnClock(ABC):
    """Being ごとの記憶のターン数を持ち、進める。"""

    @abstractmethod
    def current_turn(self, being_id: BeingId) -> int:
        """記憶のターン数。まだ手を受け取っていなければ 0。"""

    @abstractmethod
    def advance_turn(self, being_id: BeingId) -> int:
        """エージェントの 1 手を受け取ったときに呼び、ターン数を 1 進めて、進めたあとの値を返す。"""

    @abstractmethod
    def separate_turns_on_leaving(self, being_id: BeingId, *, written_in_episodes_until: int | None) -> None:
        """環境を離れたときに呼ぶ。進めるかどうかは ``MemoryTurn.separate_on_leaving`` が決める。"""


__all__ = ["MemoryTurnClock"]
