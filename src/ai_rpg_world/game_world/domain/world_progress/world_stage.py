from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.eventing import AggregateRoot, DomainEvent, new_event_stamp
from ai_rpg_world.game_world.domain.declaration.progress import WorldStageDeclaration
from ai_rpg_world.game_world.domain.declaration.progress.no_world_stages import NoWorldStages
from ai_rpg_world.game_world.domain.value_object import WorldId, WorldStageId, WorldTick

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns


@final
@dataclass(frozen=True)
class WorldStageChangedEvent(DomainEvent):
    world_id: WorldId
    before: WorldStageId
    after: WorldStageId
    at: WorldTick


@final
@dataclass(frozen=True)
class WorldStageChange:
    before: WorldStageId
    after: WorldStageId
    at: WorldTick


@final
@dataclass(frozen=True)
class WorldStageChangesTookEffectEvent(DomainEvent):
    world_id: WorldId
    changes: tuple[WorldStageChange, ...]


@final
@dataclass(frozen=True)
class WorldStageMemento:
    world_id: WorldId
    current: WorldStageId
    entered_at: WorldTick
    changes_awaiting_effect: tuple[WorldStageChange, ...]


class WorldStage(AggregateRoot[WorldStageChangedEvent | WorldStageChangesTookEffectEvent]):
    def __init__(
        self,
        world_id: WorldId,
        current: WorldStageId,
        entered_at: WorldTick,
        changes_awaiting_effect: tuple[WorldStageChange, ...] = (),
    ) -> None:
        super().__init__()
        self._world_id = world_id
        self._current = current
        self._entered_at = entered_at
        self._changes_awaiting_effect = list(changes_awaiting_effect)

    @classmethod
    def from_initial_stage(cls, world_id: WorldId, initial: WorldStageDeclaration, now: WorldTick) -> WorldStage:
        return cls(world_id, initial.stage_id, now)

    @classmethod
    def at_start(
        cls, world_id: WorldId, initial: WorldStageDeclaration | NoWorldStages, now: WorldTick
    ) -> tuple[WorldStage, ...]:
        if isinstance(initial, NoWorldStages):
            return ()
        return (cls.from_initial_stage(world_id, initial, now),)

    @classmethod
    def from_memento(cls, memento: WorldStageMemento) -> WorldStage:
        return cls(memento.world_id, memento.current, memento.entered_at, memento.changes_awaiting_effect)

    @property
    def world_id(self) -> WorldId:
        return self._world_id

    def memento(self) -> WorldStageMemento:
        return WorldStageMemento(
            world_id=self._world_id,
            current=self._current,
            entered_at=self._entered_at,
            changes_awaiting_effect=tuple(self._changes_awaiting_effect),
        )

    def enter(self, stage: WorldStageDeclaration, now: WorldTick) -> None:
        if stage.stage_id == self._current:
            return
        before = self._current
        self._current = stage.stage_id
        self._entered_at = now
        self._changes_awaiting_effect.append(WorldStageChange(before=before, after=self._current, at=now))
        self.add_event(
            WorldStageChangedEvent(
                **new_event_stamp(), world_id=self._world_id, before=before, after=self._current, at=now
            )
        )

    def changes_awaiting_effect(self) -> tuple[WorldStageChange, ...]:
        return tuple(self._changes_awaiting_effect)

    def has_changes_awaiting_effect(self) -> bool:
        return bool(self._changes_awaiting_effect)

    def note_changes_took_effect(self, changes: tuple[WorldStageChange, ...]) -> None:
        if not changes:
            return
        # 効果を当てている間に入った段階は、次に当てるまで残す
        del self._changes_awaiting_effect[: len(changes)]
        self.add_event(WorldStageChangesTookEffectEvent(**new_event_stamp(), world_id=self._world_id, changes=changes))

    def current(self) -> WorldStageId:
        return self._current

    def entered_at(self) -> WorldTick:
        return self._entered_at

    def declaration_in(self, nouns: DeclaredNouns) -> WorldStageDeclaration:
        return nouns.world_stage_of(self._current)
