"""環境を離れるとき、裏の書き起こしを待ち、まだまとめていない出来事もエピソードにしてから、環境から外れる (#2271、#2296)。"""

from __future__ import annotations

from dataclasses import dataclass

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.application.memory_writing_in_background import MemoryWritingInBackground
from ai_rpg_world.being.application.write_episodes_on_leaving import (
    EpisodesOnLeaving,
    WriteEpisodesOnLeaving,
    WriteEpisodesOnLeavingCommand,
)
from ai_rpg_world.being.application.writing_circumstances import CircumstancesOfBeings
from ai_rpg_world.being.domain.being_id import BeingId


@dataclass(frozen=True)
class LeaveEnvironmentCommand:
    being_id: BeingId


@dataclass(frozen=True)
class EnvironmentLeft:
    """``background_finished`` が False なら、上限の時間までに書き終わらなかった書き起こしがあった。"""

    background_finished: bool
    episodes: EpisodesOnLeaving


class LeaveEnvironment:
    """離れ方の各段は、途中で止まってもやり直せる。書いた出来事は印で二度書かず、外れたあとの外す段だけが残る。"""

    def __init__(
        self,
        *,
        scope: BeingScope,
        writing_in_background: MemoryWritingInBackground,
        write_episodes: WriteEpisodesOnLeaving,
    ) -> None:
        self._scope = scope
        self._writing_in_background = writing_in_background
        self._write_episodes = write_episodes

    def execute(self, command: LeaveEnvironmentCommand) -> EnvironmentLeft:
        being_id = command.being_id
        # 裏で書いた範囲が記憶に入ってから残りを書く。先に書くと、裏の範囲と残りの境目がずれる
        finished = self._writing_in_background.finish(being_id)
        episodes = self._write_episodes.execute(
            self._scope.run(lambda session: self._writing_command(session, being_id))
        )
        self._scope.run(lambda session: self._detach(session, being_id, episodes.written_in_episodes_until))
        return EnvironmentLeft(background_finished=finished, episodes=episodes)

    def _writing_command(self, session: BeingSession, being_id: BeingId) -> WriteEpisodesOnLeavingCommand:
        circumstances = CircumstancesOfBeings(session.beings())
        written = circumstances.circumstances_of(being_id)
        return WriteEpisodesOnLeavingCommand(
            being_id=being_id,
            persona=circumstances.persona_of(being_id),
            persona_text=written.persona_text,
            environment_name=written.environment_name,
            written_turn=session.memory_turns().current_turn(being_id),
        )

    def _detach(self, session: BeingSession, being_id: BeingId, written_in_episodes_until: int | None) -> None:
        session.memory_turns().separate_turns_on_leaving(being_id, written_in_episodes_until=written_in_episodes_until)
        being = session.beings().get(being_id)
        being.detach()
        session.beings().save(being)


__all__ = ["EnvironmentLeft", "LeaveEnvironment", "LeaveEnvironmentCommand"]
