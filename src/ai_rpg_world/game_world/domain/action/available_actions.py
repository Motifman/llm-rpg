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


@final
@dataclass(frozen=True)
class HiddenAction:
    """``known_to_actor`` は、できない理由を本人がもう知っていて、名前を書かれなくても理由を言ってよいとき。"""

    attempt: ActionAttempt
    reason: TextAboutPeople
    known_to_actor: bool = False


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
