from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Protocol, TypeVar, final

from ai_rpg_world.being.domain.acquaintance import AcquaintanceRepository
from ai_rpg_world.being.domain.being import Being
from ai_rpg_world.being.domain.being_repository import BeingRepository
from ai_rpg_world.being.domain.episode import EpisodeRepository
from ai_rpg_world.being.domain.memo_book import MemoBookRepository
from ai_rpg_world.being.domain.memory_turn_clock import MemoryTurnClock
from ai_rpg_world.being.domain.short_term_memory import ShortTermMemoryRepository
from ai_rpg_world.being.domain.visited_places import VisitedPlacesRepository
from ai_rpg_world.eventing import DomainEvent

_Result = TypeVar("_Result")


class BeingSession(Protocol):
    def beings(self) -> BeingRepository: ...

    def short_term_memories(self) -> ShortTermMemoryRepository: ...

    def episodes(self) -> EpisodeRepository: ...

    def memo_books(self) -> MemoBookRepository: ...

    def acquaintances(self) -> AcquaintanceRepository: ...

    def visited_places(self) -> VisitedPlacesRepository: ...

    def memory_turns(self) -> MemoryTurnClock: ...

    def commit(self) -> tuple[DomainEvent, ...]: ...

    def roll_back(self) -> None: ...


class BeingStore(Protocol):
    def add_being(self, being: Being) -> None: ...

    def session(self) -> BeingSession: ...

    def mark_checkpoint(self, label: str) -> None:
        """遊びの進行が書くチェックポイント。Being はゲームの巡りを知らないので、中身を読まない。"""
        ...

    def checkpoint(self) -> str | None: ...


@final
class BeingScope:
    """イベントは確定したものだけを配る。巻き戻した範囲のイベントを配ると、無かったことに反応してしまう。"""

    def __init__(self, store: BeingStore, handoff: Callable[[Sequence[DomainEvent]], None]) -> None:
        self._store = store
        self._handoff = handoff

    def run(self, work: Callable[[BeingSession], _Result]) -> _Result:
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


__all__ = ["BeingScope", "BeingSession", "BeingStore"]
