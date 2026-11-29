"""環境を離れるとき、裏の書き起こしを待ち、まだまとめていない出来事もエピソードにしてから、環境から外れる (#2271、#2296)。"""

from __future__ import annotations

from dataclasses import dataclass

from ai_rpg_world.being.application.memory_writing_in_background import MemoryWritingInBackground
from ai_rpg_world.being.application.write_episodes_on_leaving import (
    EpisodesOnLeaving,
    WriteEpisodesOnLeaving,
    WriteEpisodesOnLeavingCommand,
)
from ai_rpg_world.being.application.writing_circumstances import CircumstancesOfBeings
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.being_repository import BeingRepository
from ai_rpg_world.being.domain.memory_turn_clock import MemoryTurnClock


@dataclass(frozen=True)
class LeaveEnvironmentCommand:
    being_id: BeingId


@dataclass(frozen=True)
class EnvironmentLeft:
    """``background_finished`` が False なら、上限の時間までに書き終わらなかった書き起こしがあった。"""

    background_finished: bool
    episodes: EpisodesOnLeaving


class LeaveEnvironment:
    def __init__(
        self,
        *,
        writing_in_background: MemoryWritingInBackground,
        write_episodes: WriteEpisodesOnLeaving,
        circumstances: CircumstancesOfBeings,
        turn_clock: MemoryTurnClock,
        beings: BeingRepository,
    ) -> None:
        self._beings = beings
        self._writing_in_background = writing_in_background
        self._write_episodes = write_episodes
        self._circumstances = circumstances
        self._turn_clock = turn_clock

    def execute(self, command: LeaveEnvironmentCommand) -> EnvironmentLeft:
        being_id = command.being_id
        # 裏で書いた範囲が記憶に入ってから残りを書く。先に書くと、裏の範囲と残りの境目がずれる
        finished = self._writing_in_background.finish(being_id)
        circumstances = self._circumstances.circumstances_of(being_id)
        episodes = self._write_episodes.execute(
            WriteEpisodesOnLeavingCommand(
                being_id=being_id,
                persona=self._circumstances.persona_of(being_id),
                persona_text=circumstances.persona_text,
                environment_name=circumstances.environment_name,
                written_turn=self._turn_clock.current_turn(being_id),
            )
        )
        self._turn_clock.separate_turns_on_leaving(
            being_id, written_in_episodes_until=episodes.written_in_episodes_until
        )
        being = self._beings.get(being_id)
        being.detach()
        self._beings.save(being)
        return EnvironmentLeft(background_finished=finished, episodes=episodes)


__all__ = ["EnvironmentLeft", "LeaveEnvironment", "LeaveEnvironmentCommand"]
