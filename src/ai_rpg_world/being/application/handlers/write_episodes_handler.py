"""短期記憶の範囲が埋まったとき、その範囲のエピソードを書いて記憶に加える (#1824、design_decisions D1824-19)。"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.application.episode_writing import AddEpisodesToMemory, AddEpisodesToMemoryCommand
from ai_rpg_world.being.application.write_episodes import WriteEpisodes, WriteEpisodesCommand
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode_writer import EpisodeWriter
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.being.domain.short_term_memory import ShortTermMemoryRangeFilledEvent
from ai_rpg_world.being.domain.turns_written_in_episodes import TurnSpan
from ai_rpg_world.eventing import AsyncEventHandler


@dataclass(frozen=True)
class EpisodeWritingCircumstances:
    """書き起こす本人の人格の文と、いま居る環境の名前。"""

    persona_text: str
    environment_name: str


@dataclass(frozen=True)
class EpisodeRangeToWrite:
    command: WriteEpisodesCommand
    span: TurnSpan


class WriteEpisodesHandler(
    AsyncEventHandler[ShortTermMemoryRangeFilledEvent, EpisodeRangeToWrite, AddEpisodesToMemoryCommand]
):
    """範囲が埋まったときだけ受ける。いきさつが遅れた (``ShortTermMemoryBackstoryOverdueEvent``) ときは受けない。同じ範囲のエピソードを 2 回書かないため (design_decisions D1824-11)。

    ``persona_of`` は Being の保存先から人柄を引く。``circumstances_of`` は、``persona_prompt`` を分けるまで
    (#1339 / #1548)、ゲームの側がプレイヤーを走査して引く関数を渡す (design_decisions D1469-2)。どちらも保存先を引くので、
    ターンを進めるスレッドで動く ``prepare`` で呼ぶ。
    """

    def __init__(
        self,
        *,
        writer: EpisodeWriter,
        scope: BeingScope,
        persona_of: Callable[[BeingId], Persona],
        circumstances_of: Callable[[BeingId], EpisodeWritingCircumstances],
        on_already_written: Callable[[BeingId], None] | None = None,
        new_episode_id: Callable[[], str] = lambda: str(uuid.uuid4()),
    ) -> None:
        """``on_already_written`` は、書き終える前に同じ範囲を離れるときに書いていたので、入れずに捨てたときに呼ぶ。"""
        self._write = WriteEpisodes(writer)
        self._scope = scope
        self._new_episode_id = new_episode_id
        self._persona_of = persona_of
        self._circumstances_of = circumstances_of
        self._on_already_written = on_already_written

    def prepare(self, event: ShortTermMemoryRangeFilledEvent) -> EpisodeRangeToWrite:
        circumstances = self._circumstances_of(event.being_id)
        return EpisodeRangeToWrite(
            command=WriteEpisodesCommand(
                being_id=event.being_id,
                persona=self._persona_of(event.being_id),
                persona_text=circumstances.persona_text,
                experiences=event.experiences_to_write_in_episodes,
                environment_name=circumstances.environment_name,
                written_turn=event.turn,
            ),
            span=event.span_to_write_in_episodes,
        )

    def handle(self, prepared: EpisodeRangeToWrite) -> AddEpisodesToMemoryCommand:
        command = prepared.command
        return AddEpisodesToMemoryCommand(
            being_id=command.being_id,
            contents=self._write.execute(command),
            environment_name=command.environment_name,
            written_turn=command.written_turn,
            written_span=prepared.span,
            written_in_background=True,
        )

    def _add_episodes(self, session: BeingSession) -> AddEpisodesToMemory:
        return AddEpisodesToMemory(
            session.episodes(), session.short_term_memories(), new_episode_id=self._new_episode_id
        )

    def apply(self, result: AddEpisodesToMemoryCommand) -> None:
        added = self._scope.run(lambda session: self._add_episodes(session).add(result))
        if added.already_written and self._on_already_written is not None:
            self._on_already_written(result.being_id)


__all__ = ["EpisodeRangeToWrite", "EpisodeWritingCircumstances", "WriteEpisodesHandler"]
