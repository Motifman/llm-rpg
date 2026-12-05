from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.sound.sound_level import SoundLevel
from ai_rpg_world.game_world.domain.sound.sound_network import NotReached, SoundReach
from ai_rpg_world.game_world.domain.value_object import SpotId, WorldId, WorldTick


@final
@dataclass(frozen=True)
class NotedSound:
    origin: SpotId
    reach: SoundReach
    at: WorldTick


@final
@dataclass(frozen=True)
class HeardSound:
    origin: SpotId
    level: SoundLevel
    at: WorldTick


@final
@dataclass(frozen=True)
class SoundsThisTickMemento:
    world_id: WorldId
    sounds: tuple[NotedSound, ...]


@final
class SoundsThisTick:
    def __init__(self, world_id: WorldId, sounds: tuple[NotedSound, ...]) -> None:
        self._world_id = world_id
        self._sounds = list(sounds)

    @classmethod
    def start(cls, world_id: WorldId) -> SoundsThisTick:
        return cls(world_id, ())

    @classmethod
    def from_memento(cls, memento: SoundsThisTickMemento) -> SoundsThisTick:
        return cls(memento.world_id, memento.sounds)

    @property
    def world_id(self) -> WorldId:
        return self._world_id

    def memento(self) -> SoundsThisTickMemento:
        return SoundsThisTickMemento(world_id=self._world_id, sounds=tuple(self._sounds))

    def note(self, origin: SpotId, reach: SoundReach, at: WorldTick) -> None:
        self._sounds.append(NotedSound(origin=origin, reach=reach, at=at))

    def heard_at(self, spot: SpotId, from_level: SoundLevel) -> tuple[HeardSound, ...]:
        heard = []
        for sound in self._sounds:
            level = sound.reach.level_at(spot)
            if not isinstance(level, NotReached) and not level.is_below(from_level):
                heard.append(HeardSound(origin=sound.origin, level=level, at=sound.at))
        return tuple(heard)

    def clear(self) -> None:
        self._sounds.clear()
