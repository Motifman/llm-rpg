"""古い世界のインメモリのリポジトリを、範囲 (BeingScope) の形で渡す橋渡し。古い世界と一緒に #2236 で消す。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.being.application.being_store import BeingSession, BeingStore
from ai_rpg_world.being.domain.acquaintance import AcquaintanceRepository
from ai_rpg_world.being.domain.being import Being
from ai_rpg_world.being.domain.being_repository import BeingRepository
from ai_rpg_world.being.domain.episode import EpisodeRepository
from ai_rpg_world.being.domain.memo_book import MemoBookRepository
from ai_rpg_world.being.domain.memory_turn_clock import MemoryTurnClock
from ai_rpg_world.being.domain.short_term_memory import ShortTermMemoryRepository
from ai_rpg_world.being.domain.visited_places import VisitedPlacesRepository
from ai_rpg_world.domain.being.exception.being_exceptions import BeingAlreadyStoredException, BeingNotFoundException
from ai_rpg_world.eventing import DomainEvent


@final
@dataclass(frozen=True)
class OldWorldBeingRepositories:
    beings: BeingRepository
    short_term_memories: ShortTermMemoryRepository
    episodes: EpisodeRepository
    memo_books: MemoBookRepository
    acquaintances: AcquaintanceRepository
    visited_places: VisitedPlacesRepository
    memory_turns: MemoryTurnClock


@final
class OldWorldBeingSession(BeingSession):
    """インメモリのリポジトリは save のたびに書いて配り手に渡すので、commit は何も返さず、roll_back は何も戻さない。

    古い世界は今も巻き戻さないので、振る舞いは変わらない。
    """

    def __init__(self, repositories: OldWorldBeingRepositories) -> None:
        self._repositories = repositories

    def beings(self) -> BeingRepository:
        return self._repositories.beings

    def short_term_memories(self) -> ShortTermMemoryRepository:
        return self._repositories.short_term_memories

    def episodes(self) -> EpisodeRepository:
        return self._repositories.episodes

    def memo_books(self) -> MemoBookRepository:
        return self._repositories.memo_books

    def acquaintances(self) -> AcquaintanceRepository:
        return self._repositories.acquaintances

    def visited_places(self) -> VisitedPlacesRepository:
        return self._repositories.visited_places

    def memory_turns(self) -> MemoryTurnClock:
        return self._repositories.memory_turns

    def commit(self) -> tuple[DomainEvent, ...]:
        return ()

    def roll_back(self) -> None:
        pass


@final
class OldWorldBeingStore(BeingStore):
    def __init__(self, repositories: OldWorldBeingRepositories) -> None:
        self._repositories = repositories
        self._checkpoint: str | None = None

    def add_being(self, being: Being) -> None:
        try:
            self._repositories.beings.get(being.being_id)
        except BeingNotFoundException:
            self._repositories.beings.save(being)
            return
        raise BeingAlreadyStoredException(f"Being({being.being_id}) is already stored")

    def session(self) -> OldWorldBeingSession:
        return OldWorldBeingSession(self._repositories)

    def mark_checkpoint(self, label: str) -> None:
        self._checkpoint = label

    def checkpoint(self) -> str | None:
        return self._checkpoint


__all__ = ["OldWorldBeingRepositories", "OldWorldBeingSession", "OldWorldBeingStore"]
