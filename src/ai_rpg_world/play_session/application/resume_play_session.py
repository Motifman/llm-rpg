from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.being.application.enter_environment import EnterEnvironment, EnterEnvironmentCommand
from ai_rpg_world.game_world.domain.value_object import WorldId
from ai_rpg_world.play_session.application.play_state_store import PlayScope, PlayStateSession
from ai_rpg_world.play_session.domain.turn_rounds import RoundCount, RoundsStoppedAs


@final
@dataclass(frozen=True)
class ResumePlaySessionCommand:
    world: WorldId
    more_rounds: RoundCount


@final
class ResumePlaySession:
    def __init__(self, *, scope: PlayScope, enter_environment: EnterEnvironment) -> None:
        self._scope = scope
        self._enter_environment = enter_environment

    def __call__(self, command: ResumePlaySessionCommand) -> None:
        reentering = self._scope.run(lambda session: _resumed(session, command))
        # 終わりで止めた run は全員が環境から離れているので、最初の取り決めで入り直してから続ける
        for entering in reentering:
            self._enter_environment.execute(entering)


def _resumed(session: PlayStateSession, command: ResumePlaySessionCommand) -> tuple[EnterEnvironmentCommand, ...]:
    rounds = session.turn_rounds().get(command.world)
    left_environment = rounds.stopped_as is RoundsStoppedAs.ENDED
    rounds.resume(command.more_rounds)
    if not left_environment:
        return ()
    cast = session.casts().get(command.world)
    return tuple(
        EnterEnvironmentCommand(
            being_id=member.being_id, environment_id=command.world.value, entry=cast.entry_of(member.person)
        )
        for member in cast.members()
    )
