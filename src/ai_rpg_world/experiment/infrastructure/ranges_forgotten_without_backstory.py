from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import final

from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.short_term_memory import (
    ShortTermMemoryBackstoryAddedEvent,
    ShortTermMemoryOldestTurnsDroppedEvent,
)
from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.domain.value_object import WorldId


@final
@dataclass(frozen=True, kw_only=True)
class RangeForgottenWithoutBackstory:
    """``until_turn`` は Being のターンの番号で、世界の tick とは別に進む。"""

    being_id: BeingId
    until_turn: int
    experience_count: int
    until_world_tick: int | None
    at_world_tick: int | None
    backstory_came_later: bool = False


@final
class RangesForgottenWithoutBackstory:
    def __init__(self, world: WorldId) -> None:
        self._world = world
        self._ranges: list[RangeForgottenWithoutBackstory] = []

    @property
    def ranges(self) -> tuple[RangeForgottenWithoutBackstory, ...]:
        return tuple(self._ranges)

    def receive(self, events: Sequence[DomainEvent], *, at_world_tick: int | None) -> None:
        for event in events:
            match event:
                case ShortTermMemoryOldestTurnsDroppedEvent():
                    self._ranges.append(self._forgotten(event, at_world_tick))
                case ShortTermMemoryBackstoryAddedEvent():
                    self._note_late_backstory(event)

    def _forgotten(
        self, event: ShortTermMemoryOldestTurnsDroppedEvent, at_world_tick: int | None
    ) -> RangeForgottenWithoutBackstory:
        ticks = [
            int(order.value)
            for experience in event.dropped
            if (order := experience.order) is not None and order.environment == self._world.value
        ]
        return RangeForgottenWithoutBackstory(
            being_id=event.being_id,
            until_turn=event.until_turn,
            experience_count=len(event.dropped),
            until_world_tick=max(ticks, default=None),
            at_world_tick=at_world_tick,
        )

    def _note_late_backstory(self, event: ShortTermMemoryBackstoryAddedEvent) -> None:
        # あとの範囲のいきさつは、忘れた範囲の出来事を材料に持たない。終わりが同じものだけが、忘れた分を書いている
        self._ranges = [
            replace(one, backstory_came_later=True)
            if (one.being_id, one.until_turn) == (event.being_id, event.backstory.until_turn)
            else one
            for one in self._ranges
        ]
