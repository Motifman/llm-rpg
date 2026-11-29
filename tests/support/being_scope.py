"""インメモリのリポジトリを、範囲 (BeingScope) の形で渡す試験用の部品。渡さなかったリポジトリは空のインメモリにする。"""

from __future__ import annotations

from typing import Any, cast

from ai_rpg_world.being.application.being_store import BeingScope
from ai_rpg_world.being.domain.being_repository import BeingRepository
from ai_rpg_world.being.infrastructure.in_memory_acquaintance_repository import InMemoryAcquaintanceRepository
from ai_rpg_world.being.infrastructure.in_memory_being_repository import InMemoryBeingRepository
from ai_rpg_world.being.infrastructure.in_memory_episode_repository import InMemoryEpisodeRepository
from ai_rpg_world.being.infrastructure.in_memory_memo_book_repository import InMemoryMemoBookRepository
from ai_rpg_world.being.infrastructure.in_memory_memory_turn_clock import InMemoryMemoryTurnClock
from ai_rpg_world.being.infrastructure.in_memory_short_term_memory_repository import (
    InMemoryShortTermMemoryRepository,
)
from ai_rpg_world.being.infrastructure.in_memory_visited_places_repository import InMemoryVisitedPlacesRepository
from ai_rpg_world.being.infrastructure.old_world.old_world_being_store import (
    OldWorldBeingRepositories,
    OldWorldBeingStore,
)
from tests.event_handoff_helpers import discard_events


def in_memory_being_scope(
    *,
    beings: Any = None,
    short_term_memories: Any = None,
    episodes: Any = None,
    memo_books: Any = None,
    acquaintances: Any = None,
    visited_places: Any = None,
    memory_turns: Any = None,
) -> BeingScope:
    repositories = OldWorldBeingRepositories(
        beings=cast(BeingRepository, beings if beings is not None else InMemoryBeingRepository()),
        short_term_memories=short_term_memories
        if short_term_memories is not None
        else InMemoryShortTermMemoryRepository(handoff=discard_events),
        episodes=episodes if episodes is not None else InMemoryEpisodeRepository(handoff=discard_events),
        memo_books=memo_books if memo_books is not None else InMemoryMemoBookRepository(handoff=discard_events),
        acquaintances=acquaintances
        if acquaintances is not None
        else InMemoryAcquaintanceRepository(handoff=discard_events),
        visited_places=visited_places if visited_places is not None else InMemoryVisitedPlacesRepository(),
        memory_turns=memory_turns if memory_turns is not None else InMemoryMemoryTurnClock(),
    )
    return BeingScope(OldWorldBeingStore(repositories), discard_events)
