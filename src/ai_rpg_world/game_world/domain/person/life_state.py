from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.value_object import MonsterId, PersonId, StatusEffectType, WorldTick

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns


@final
@dataclass(frozen=True)
class StruckByPerson:
    person: PersonId

    def require_declared_in(self, nouns: DeclaredNouns) -> None:
        nouns.require_declared_character(self.person)


@final
@dataclass(frozen=True)
class StruckByMonster:
    monster: MonsterId

    def require_declared_in(self, nouns: DeclaredNouns) -> None:
        pass


@final
@dataclass(frozen=True)
class Starvation:
    def require_declared_in(self, nouns: DeclaredNouns) -> None:
        pass


@final
@dataclass(frozen=True)
class SufferedStatusEffect:
    kind: StatusEffectType

    def require_declared_in(self, nouns: DeclaredNouns) -> None:
        nouns.require_declared_status_effect(self.kind)


@final
@dataclass(frozen=True)
class WorldHappening:
    def require_declared_in(self, nouns: DeclaredNouns) -> None:
        pass


FallCause = StruckByPerson | StruckByMonster | Starvation | SufferedStatusEffect | WorldHappening


@final
@dataclass(frozen=True)
class Alive:
    pass


@final
@dataclass(frozen=True)
class Down:
    fell_at: WorldTick
    cause: FallCause


@final
@dataclass(frozen=True)
class Dead:
    died_at: WorldTick


LifeState = Alive | Down | Dead


@final
@dataclass(frozen=True)
class DiedAfterFalling:
    pass


@final
@dataclass(frozen=True)
class DiedOnTheSpot:
    pass


HowPersonDied = DiedAfterFalling | DiedOnTheSpot
