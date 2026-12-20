from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.sound.sound_level import SoundLevel
from ai_rpg_world.game_world.domain.sound.sound_network import NotReached, SoundReach
from ai_rpg_world.game_world.domain.value_object import MonsterId, SpotId, WorldId, WorldTick

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns


@final
@dataclass(frozen=True)
class MadeByNoMonster:
    pass


@final
@dataclass(frozen=True)
class NotedSound:
    origin: SpotId
    reach: SoundReach
    at: WorldTick
    made_by: MonsterId | MadeByNoMonster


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
    def at_start(cls, world_id: WorldId, nouns: DeclaredNouns) -> tuple[SoundsThisTick, ...]:
        # モンスターのいない世界は帳簿の行を持たない。行の無い古い world.sqlite を続きから回せるようにするため (D2421)
        if not nouns.all_monster_spawns():
            return ()
        return (cls.start(world_id),)

    @staticmethod
    def kept_in(nouns: DeclaredNouns, kept: Callable[[], SoundsThisTick]) -> SoundsThisTick | NoMonsterListening:
        if not nouns.all_monster_spawns():
            return NoMonsterListening()
        return kept()

    @classmethod
    def from_memento(cls, memento: SoundsThisTickMemento) -> SoundsThisTick:
        return cls(memento.world_id, memento.sounds)

    @property
    def world_id(self) -> WorldId:
        return self._world_id

    def memento(self) -> SoundsThisTickMemento:
        return SoundsThisTickMemento(world_id=self._world_id, sounds=tuple(self._sounds))

    def note(self, origin: SpotId, reach: SoundReach, at: WorldTick, made_by: MonsterId | MadeByNoMonster) -> None:
        self._sounds.append(NotedSound(origin=origin, reach=reach, at=at, made_by=made_by))

    def heard_at(self, spot: SpotId, from_level: SoundLevel, listener: MonsterId) -> tuple[HeardSound, ...]:
        heard = []
        for sound in self._sounds:
            # 自分の鳴らした音 (歩き去った場所の足音) を聞くと、元いた場所へ戻り続ける (D2421)
            if sound.made_by == listener:
                continue
            level = sound.reach.level_at(spot)
            if not isinstance(level, NotReached) and not level.is_below(from_level):
                heard.append(HeardSound(origin=sound.origin, level=level, at=sound.at))
        return tuple(heard)

    def clear(self) -> None:
        self._sounds.clear()


@final
class NoMonsterListening:
    def note(self, origin: SpotId, reach: SoundReach, at: WorldTick, made_by: MonsterId | MadeByNoMonster) -> None:
        pass

    def heard_at(self, spot: SpotId, from_level: SoundLevel, listener: MonsterId) -> tuple[HeardSound, ...]:
        return ()

    def clear(self) -> None:
        pass
