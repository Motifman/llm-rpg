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
        # 離れるときに短期記憶から書き起こすので、預かった観測はその前に渡す (#2432)
        self._scope.run(lambda session: session.turn_rounds().get(command.world).let_everyone_stop_choosing())
        cast_members = self._scope.run(lambda session: session.casts().get(command.world).members())
        # 離れるときは LLM で書き起こすので、遊びの進行の範囲の外で呼ぶ
        return tuple(
            PersonLeftEnvironment(
                member.person, self._leave_environment.execute(LeaveEnvironmentCommand(member.being_id))
            )
            for member in cast_members
        )
