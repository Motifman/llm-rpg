"""環境を離れるときに、短期記憶のまだまとめていない出来事から、Being 本人がエピソードを書いて記憶に加える (#1626、design_decisions D1824-23)。"""

from __future__ import annotations

from dataclasses import dataclass

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.application.episode_writing import (
    AddEpisodesToMemory,
    AddEpisodesToMemoryCommand,
    EpisodeWritingResult,
)
from ai_rpg_world.being.application.recent_events_text import experience_lines
from ai_rpg_world.being.application.write_episodes import WriteEpisodes, WriteEpisodesCommand
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode_writer import EpisodeWriter, EpisodeWritingGotNoUsableReply
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.being.domain.short_term_memory import Experience
from ai_rpg_world.being.domain.turns_written_in_episodes import TurnSpan


@dataclass(frozen=True)
class WriteEpisodesOnLeavingCommand:
    being_id: BeingId
    persona: Persona
    persona_text: str
    environment_name: str
    written_turn: int


@dataclass(frozen=True)
class EpisodesOnLeaving:
    """``result`` が None なら、まとめていない出来事が行にならず、書き手を呼ばなかったか、書き手が使える返事を得られなかった。

    ``not_written_because`` があるときは、出来事に印を付けていない。

    ``awaited_until_turn`` は、まだいきさつを待っている範囲の終わり (待っていなければ None)。その範囲のエピソードを
    裏で書き終えていなければ、ここで一緒に書く。
    """

    experience_count: int
    result: EpisodeWritingResult | None
    awaited_until_turn: int | None = None
    written_in_episodes_until: int | None = None
    not_written_because: str | None = None


class WriteEpisodesOnLeaving:
    """まだエピソードに書いていない出来事だけを書く。範囲が埋まって裏で書いている途中の範囲も含める。

    書いたら短期記憶の印が進み、出来事は残る。書けなければ印を進めず、次に離れるときに書き直せるようにする。
    書き手が使える返事を得られなかったときは理由を返し、それ以外の例外はそのまま投げる。
    """

    def __init__(self, scope: BeingScope, writer: EpisodeWriter) -> None:
        self._scope = scope
        self._write_episodes = WriteEpisodes(writer)

    def execute(self, command: WriteEpisodesOnLeavingCommand) -> EpisodesOnLeaving:
        # 書き手 (LLM) を待つあいだは範囲を開かない。材料を読む範囲と、書いたものを入れる範囲に分ける
        experiences, span, awaited_until_turn = self._scope.run(lambda session: self._material(session, command))
        if experience_lines(experiences) is None:
            written_until = self._scope.run(lambda session: self._mark_without_writing(session, command, span))
            return EpisodesOnLeaving(
                experience_count=len(experiences),
                result=None,
                awaited_until_turn=awaited_until_turn,
                written_in_episodes_until=written_until,
            )
        try:
            contents = self._write_episodes.execute(
                WriteEpisodesCommand(
                    being_id=command.being_id,
                    persona=command.persona,
                    persona_text=command.persona_text,
                    experiences=experiences,
                    environment_name=command.environment_name,
                    written_turn=command.written_turn,
                )
            )
        # LLM が空や崩れた返事を返すのは不具合ではないので、止めずに理由を返す (#2560、#2563)
        except EpisodeWritingGotNoUsableReply as failure:
            return EpisodesOnLeaving(
                experience_count=len(experiences),
                result=None,
                awaited_until_turn=awaited_until_turn,
                written_in_episodes_until=self._scope.run(
                    lambda session: session.short_term_memories().get(command.being_id).written_in_episodes_until
                ),
                not_written_because=str(failure),
            )
        result, written_until = self._scope.run(
            lambda session: self._add(
                session,
                AddEpisodesToMemoryCommand(
                    being_id=command.being_id,
                    contents=contents,
                    environment_name=command.environment_name,
                    written_turn=command.written_turn,
                    written_span=span,
                    written_in_background=False,
                ),
            )
        )
        return EpisodesOnLeaving(
            experience_count=len(experiences),
            result=result,
            awaited_until_turn=awaited_until_turn,
            written_in_episodes_until=written_until,
        )

    def _material(
        self, session: BeingSession, command: WriteEpisodesOnLeavingCommand
    ) -> tuple[tuple[Experience, ...], TurnSpan | None, int | None]:
        memory = session.short_term_memories().get(command.being_id)
        awaited = memory.awaited_backstory
        return (
            memory.unsummarized(),
            memory.span_of_unsummarized(),
            awaited.until_turn if awaited is not None else None,
        )

    def _mark_without_writing(
        self, session: BeingSession, command: WriteEpisodesOnLeavingCommand, span: TurnSpan | None
    ) -> int | None:
        memory = session.short_term_memories().get(command.being_id)
        if span is not None:
            memory.mark_written_in_episodes(span)
            session.short_term_memories().save(memory)
        return memory.written_in_episodes_until

    def _add(self, session: BeingSession, add: AddEpisodesToMemoryCommand) -> tuple[EpisodeWritingResult, int | None]:
        result = AddEpisodesToMemory(session.episodes(), session.short_term_memories()).add(add)
        return result, session.short_term_memories().get(add.being_id).written_in_episodes_until


__all__ = ["EpisodesOnLeaving", "WriteEpisodesOnLeaving", "WriteEpisodesOnLeavingCommand"]
