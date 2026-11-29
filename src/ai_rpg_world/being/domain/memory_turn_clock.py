"""Being の記憶のターン数。世界の tick ではなく本人の歩みで進み、環境を跨いでも続く。"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.domain.being.exception.being_exceptions import MemoryTurnValidationException


def require_memory_turn(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise MemoryTurnValidationException(f"turn must be int >= 0 (got {value!r})")
    return value


class MemoryTurnReader(ABC):
    """Being の記憶のターン数を読む。

    進めるのは 1 手を受け取る側と、環境を離れる側だけにする。記憶にターン数を付ける側は読むだけで、
    時計を進めない。
    """

    @abstractmethod
    def current_turn(self, being_id: BeingId) -> int:
        """記憶のターン数。まだ手を受け取っていなければ 0。"""


class MemoryTurnClock(MemoryTurnReader):
    """Being ごとの記憶のターン数を持ち、進める。"""

    @abstractmethod
    def advance_turn(self, being_id: BeingId) -> int:
        """エージェントの 1 手を受け取ったときに呼び、ターン数を 1 進めて、進めたあとの値を返す。"""

    def separate_turns_on_leaving(self, being_id: BeingId, *, written_in_episodes_until: int | None) -> None:
        """環境を離れたときに呼ぶ。エピソードに書いた所がいまのターンより先なら、ターンを 1 進める。

        最後の 1 手のあとに届いた観測は次のターンに入るので、そのまま離れると、入り直したあとの最初の 1 手が
        エピソードに書いた所と同じターンになり、書いていない出来事を書いたことにしてしまう。
        """
        if written_in_episodes_until is not None and written_in_episodes_until > self.current_turn(being_id):
            self.advance_turn(being_id)

    @abstractmethod
    def replace_all_by_being(self, being_id: BeingId, *, turn: int) -> None:
        """snapshot の復元用に、ターン数を置き換える (design_decisions 27)。

        0 以上の int でなければ、何も変えずに ``MemoryTurnValidationException`` を投げる。
        """


__all__ = [
    "MemoryTurnClock",
    "MemoryTurnReader",
    "require_memory_turn",
]
