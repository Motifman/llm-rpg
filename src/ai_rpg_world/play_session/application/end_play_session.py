from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.being.application.leave_environment import EnvironmentLeft, LeaveEnvironment, LeaveEnvironmentCommand
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId
from ai_rpg_world.play_session.domain.cast import CastRepository


@final
@dataclass(frozen=True)
class EndPlaySessionCommand:
    world: WorldId


@final
@dataclass(frozen=True)
class PersonLeftEnvironment:
    person: PersonId
    left: EnvironmentLeft


@final
class EndPlaySession:
    def __init__(self, *, casts: CastRepository, leave_environment: LeaveEnvironment) -> None:
        self._casts = casts
        self._leave_environment = leave_environment

    def __call__(self, command: EndPlaySessionCommand) -> tuple[PersonLeftEnvironment, ...]:
        cast = self._casts.get(command.world)
        return tuple(
            PersonLeftEnvironment(
                person, self._leave_environment.execute(LeaveEnvironmentCommand(cast.being_of(person)))
            )
            for person in cast.people()
        )
