from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
from ai_rpg_world.game_world.domain.people import TextAboutPeople

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign


@final
@dataclass(frozen=True)
class Doable:
    pass


@final
@dataclass(frozen=True)
class NotNow:
    reason: TextAboutPeople


# 並べると選んで断られるだけなので【選べる操作】に出さない (#2511)
@final
@dataclass(frozen=True)
class NotInThisStage:
    pass


@final
@dataclass(frozen=True)
class AvailableAction:
    attempt: ActionAttempt
    standing: Doable | NotNow | NotInThisStage


# 【選べる操作】には出さない。本人が名前を挙げて選んだときにだけ、断る理由を返す (#2539)
@final
@dataclass(frozen=True)
class HiddenAction:
    attempt: ActionAttempt
    reason: TextAboutPeople


@final
@dataclass(frozen=True)
class AvailableActions:
    actions: tuple[AvailableAction, ...]
    hidden: tuple[HiddenAction, ...] = ()

    @classmethod
    def of(cls, judged: Iterable[AvailableAction | HiddenAction]) -> AvailableActions:
        listed = tuple(judged)
        return cls(
            actions=tuple(action for action in listed if isinstance(action, AvailableAction)),
            hidden=tuple(action for action in listed if isinstance(action, HiddenAction)),
        )
