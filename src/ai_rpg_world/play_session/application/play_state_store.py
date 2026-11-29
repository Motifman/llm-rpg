from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Protocol, TypeVar, final

from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.play_session.domain.cast import CastRepository
from ai_rpg_world.play_session.domain.turn_rounds import TurnRoundsRepository

_Result = TypeVar("_Result")


class PlayStateSession(Protocol):
    def casts(self) -> CastRepository: ...

    def turn_rounds(self) -> TurnRoundsRepository: ...

    def commit(self) -> tuple[DomainEvent, ...]: ...

    def roll_back(self) -> None: ...


class PlayStateStore(Protocol):
    def session(self) -> PlayStateSession: ...


@final
class PlayScope:
    """イベントは確定したものだけを配る。巻き戻した範囲のイベントを配ると、無かったことに反応してしまう。"""

    def __init__(self, store: PlayStateStore, handoff: Callable[[Sequence[DomainEvent]], None]) -> None:
        self._store = store
        self._handoff = handoff

    def run(self, work: Callable[[PlayStateSession], _Result]) -> _Result:
        session = self._store.session()
        try:
            result = work(session)
        except BaseException:
            session.roll_back()
            raise
        events = session.commit()
        if events:
            self._handoff(events)
        return result


__all__ = ["PlayScope", "PlayStateSession", "PlayStateStore"]
