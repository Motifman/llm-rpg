from __future__ import annotations

from dataclasses import dataclass

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.contract import EnvironmentEntry
from ai_rpg_world.being.domain.being_id import BeingId


@dataclass(frozen=True)
class EnterEnvironmentCommand:
    being_id: BeingId
    environment_id: str
    entry: EnvironmentEntry


class EnterEnvironment:
    def __init__(self, scope: BeingScope) -> None:
        self._scope = scope

    def execute(self, command: EnterEnvironmentCommand) -> None:
        self._scope.run(lambda session: self._execute(session, command))

    def _execute(self, session: BeingSession, command: EnterEnvironmentCommand) -> None:
        beings = session.beings()
        acquaintances = session.acquaintances()
        being = beings.get(command.being_id)
        being.enter(command.environment_id, command.entry)
        turn = session.memory_turns().current_turn(command.being_id)
        # 入ったことを先に保存すると、紹介の記録で失敗したとき、同じコマンドをやり直しても入り直せず断られる。
        # 紹介の記録は知っている相手を変えないので、やり直しても重ならない
        roster = acquaintances.get(command.being_id)
        for introduction in command.entry.introductions:
            roster.introduce(
                environment_name=command.entry.environment_name,
                name=introduction.name,
                turn=turn,
                relation_note=introduction.relation_note,
            )
        acquaintances.save(roster)
        beings.save(being)


__all__ = ["EnterEnvironment", "EnterEnvironmentCommand"]
