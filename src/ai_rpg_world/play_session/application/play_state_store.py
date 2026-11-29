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

    def session_in_open_transaction(self) -> PlayStateSession:
        """同じ接続で開いている世界のトランザクションに乗る範囲。確定と巻き戻しは世界に任せ、自分では行を書くだけ。"""
        ...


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

    def with_the_world(self, work: Callable[[PlayStateSession], None]) -> PlayChangesCommittedWithTheWorld:
        return PlayChangesCommittedWithTheWorld(self._store, self._handoff, work)


@final
class PlayChangesCommittedWithTheWorld:
    """遊びの進行の変更を、世界と同じトランザクションで確定させる。巡りは世界の tick と 1 対 1 に進むので、間で落ちてずれないように (#2346)。"""

    def __init__(
        self,
        store: PlayStateStore,
        handoff: Callable[[Sequence[DomainEvent]], None],
        work: Callable[[PlayStateSession], None],
    ) -> None:
        self._store = store
        self._handoff = handoff
        self._work = work
        self._written: tuple[DomainEvent, ...] = ()

    def write(self) -> None:
        session = self._store.session_in_open_transaction()
        try:
            self._work(session)
        except BaseException:
            session.roll_back()
            raise
        self._written = session.commit()

    def hand_off(self) -> None:
        written, self._written = self._written, ()
        if written:
            self._handoff(written)

    def discard(self) -> None:
        self._written = ()


__all__ = ["PlayChangesCommittedWithTheWorld", "PlayScope", "PlayStateSession", "PlayStateStore"]
