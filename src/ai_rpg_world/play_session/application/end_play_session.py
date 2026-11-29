from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.being.application.leave_environment import EnvironmentLeft, LeaveEnvironment, LeaveEnvironmentCommand
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId
from ai_rpg_world.play_session.application.play_state_store import PlayScope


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
    def __init__(self, *, scope: PlayScope, leave_environment: LeaveEnvironment) -> None:
        self._scope = scope
        self._leave_environment = leave_environment

    def __call__(self, command: EndPlaySessionCommand) -> tuple[PersonLeftEnvironment, ...]:
        cast_members = self._scope.run(
            lambda session: tuple(
                (person, session.casts().get(command.world).being_of(person))
                for person in session.casts().get(command.world).people()
            )
        )
        # 離れるときは LLM で書き起こすので、遊びの進行の範囲の外で呼ぶ
        return tuple(
            PersonLeftEnvironment(person, self._leave_environment.execute(LeaveEnvironmentCommand(being_id)))
            for person, being_id in cast_members
        )
