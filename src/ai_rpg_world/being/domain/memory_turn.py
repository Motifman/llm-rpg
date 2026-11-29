"""Being の記憶のターン数を持つ集約。世界の tick ではなく本人の歩みで進み、環境を跨いでも続く。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.domain.being.exception.being_exceptions import (
    BeingValidationException,
    MemoryTurnValidationException,
)
from ai_rpg_world.eventing import AggregateRoot, DomainEvent


def require_memory_turn(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise MemoryTurnValidationException(f"turn must be int >= 0 (got {value!r})")
    return value


@final
@dataclass(frozen=True)
class MemoryTurnMemento:
    being_id: BeingId
    turn: int

    def __post_init__(self) -> None:
        require_memory_turn(self.turn)


class MemoryTurn(AggregateRoot[DomainEvent]):
    def __init__(self, being_id: BeingId, turn: int = 0) -> None:
        super().__init__()
        if not isinstance(being_id, BeingId):
            raise BeingValidationException(f"being_id must be BeingId, got {type(being_id).__name__}")
        self._being_id = being_id
        self._turn = require_memory_turn(turn)

    @classmethod
    def start(cls, being_id: BeingId) -> MemoryTurn:
        return cls(being_id)

    @classmethod
    def from_memento(cls, memento: MemoryTurnMemento) -> MemoryTurn:
        return cls(memento.being_id, memento.turn)

    def memento(self) -> MemoryTurnMemento:
        return MemoryTurnMemento(being_id=self._being_id, turn=self._turn)

    @property
    def being_id(self) -> BeingId:
        return self._being_id

    @property
    def turn(self) -> int:
        return self._turn

    def advance(self) -> None:
        self._turn += 1

    def separate_on_leaving(self, *, written_in_episodes_until: int | None) -> None:
        """エピソードに書いた所がいまのターンより先なら、ターンを 1 進める。

        最後の 1 手のあとに届いた観測は次のターンに入るので、そのまま離れると、入り直したあとの最初の 1 手が
        エピソードに書いた所と同じターンになり、書いていない出来事を書いたことにしてしまう。
        """
        if written_in_episodes_until is not None and written_in_episodes_until > self._turn:
            self.advance()


__all__ = ["MemoryTurn", "MemoryTurnMemento", "require_memory_turn"]
