from __future__ import annotations

import logging
import math
from pathlib import Path
from threading import Event, get_ident
from time import monotonic, sleep
from typing import Any

import pytest

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.application.end_being_turn import EndBeingTurn, EndBeingTurnCommand
from ai_rpg_world.being.application.handlers.write_backstory_handler import WriteBackstoryHandler
from ai_rpg_world.being.application.handlers.write_episodes_handler import WriteEpisodesHandler
from ai_rpg_world.being.application.memory_writing_in_background import MemoryWritingDefect
from ai_rpg_world.being.application.writing_circumstances import CircumstancesOfBeings
from ai_rpg_world.being.contract import UNKNOWN, Observation, ObservedTime, SeenOrHeard
from ai_rpg_world.being.domain.backstory_writer import BackstoryWritingGotNoUsableReply, WrittenBackstory
from ai_rpg_world.being.domain.being import Being
from ai_rpg_world.being.domain.being_attachment import BeingAttachment
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode_writer import EpisodeContents, EpisodeWriter, EpisodeWritingGotNoUsableReply
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.being.domain.short_term_memory import RECENT_TURNS
from ai_rpg_world.being.domain.turns_written_in_episodes import TurnSpan
from ai_rpg_world.being.infrastructure.in_memory_being_repository import InMemoryBeingRepository
from ai_rpg_world.being.infrastructure.in_memory_episode_repository import InMemoryEpisodeRepository
from ai_rpg_world.being.infrastructure.in_memory_memory_turn_clock import InMemoryMemoryTurnClock
from ai_rpg_world.being.infrastructure.in_memory_short_term_memory_repository import (
    InMemoryShortTermMemoryRepository,
)
from ai_rpg_world.being.infrastructure.memory_writing_on_threads import MemoryWritingOnThreads
from ai_rpg_world.being.infrastructure.persistence.sqlite_being_store import SqliteBeingStore
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from tests.event_handoff_helpers import discard_events
from tests.support.being_scope import in_memory_being_scope

GEN = BeingId("gen")


def _seen(body: str) -> Observation:
    return Observation(
        body=body,
        route=SeenOrHeard(),
        time=ObservedTime(display="1日目 朝"),
        subject_is_self=False,
        subject_name=UNKNOWN,
        source=UNKNOWN,
        place=UNKNOWN,
        addressed_to_self=UNKNOWN,
    )


class _FailingWriter(EpisodeWriter):
    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        raise EpisodeWritingGotNoUsableReply("LlmApiCallException: no reply in 95 seconds")


class _RefusedForPaymentWriter(EpisodeWriter):
    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        raise EpisodeWritingGotNoUsableReply("LlmApiCallException: 402", refused_for_payment=True)


class _RefusedForPaymentBackstoryWriter(ScriptedBackstoryWriter):
    def write(self, **_: Any) -> WrittenBackstory:
        raise BackstoryWritingGotNoUsableReply("LlmApiCallException: 402", refused_for_payment=True)


class _BrokenWriter(EpisodeWriter):
    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        raise KeyError("a bug in our code")


class _FailingBackstoryWriter(ScriptedBackstoryWriter):
    def write(self, **_: Any) -> WrittenBackstory:
        raise BackstoryWritingGotNoUsableReply("BackstoryWritingResponseException: no flow")


class _BlockedBackstoryWriter(ScriptedBackstoryWriter):
    def __init__(self, release: Event) -> None:
        super().__init__()
        self._release = release

    def write(self, **kwargs: Any) -> WrittenBackstory:
        assert self._release.wait(2)
        return super().write(**kwargs)


class _BlockedWriter(ScriptedEpisodeWriter):
    def __init__(self, release: Event) -> None:
        super().__init__()
        self._release = release

    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        assert self._release.wait(2)
        return super().write(persona=persona, persona_text=persona_text, events_text=events_text)


class _Gen:
    """20 ターンぶん出来事を見て、範囲が埋まったところでターンを終えるゲン。"""

    def __init__(
        self,
        episode_writer: EpisodeWriter,
        *,
        backstory_writer: ScriptedBackstoryWriter | None = None,
        wait_limit_seconds: float = 2.0,
        max_pending: int = 100,
        attached: bool = True,
    ) -> None:
        beings = InMemoryBeingRepository()
        beings.add_if_absent(
            Being(
                being_id=GEN,
                persona=Persona(name="ゲン"),
                attachment=BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村")
                if attached
                else None,
            )
        )
        self.writing = MemoryWritingOnThreads(wait_limit_seconds=wait_limit_seconds, max_pending=max_pending)
        self.memories = InMemoryShortTermMemoryRepository(handoff=self.writing.handoff)
        self.episodes = InMemoryEpisodeRepository(handoff=discard_events)
        self.backstory_writer = backstory_writer or ScriptedBackstoryWriter()
        self.writing.write_with(
            backstory_writer=self.backstory_writer,
            episode_writer=episode_writer,
            scope=in_memory_being_scope(beings=beings, short_term_memories=self.memories, episodes=self.episodes),
        )
        memory = self.memories.get(GEN)
        for turn in range(20):
            memory.perceive(_seen(f"ターン {turn + 1} の出来事"), current_turn=turn)
        self.memories.save(memory)
        self.clock = clock = InMemoryMemoryTurnClock()
        for _ in range(20 - clock.current_turn(GEN)):
            clock.advance_turn(GEN)
        self.end_turn = EndBeingTurn(in_memory_being_scope(short_term_memories=self.memories, memory_turns=clock))


class _ThreadNotingWriter(ScriptedEpisodeWriter):
    def __init__(self) -> None:
        super().__init__()
        self.threads: list[int] = []

    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        self.threads.append(get_ident())
        return super().write(persona=persona, persona_text=persona_text, events_text=events_text)


def _fill_recent_turns(session: BeingSession) -> None:
    memory = session.short_term_memories().get(GEN)
    for turn in range(RECENT_TURNS):
        memory.perceive(_seen(f"ターン {turn + 1} の出来事"), current_turn=turn)
    session.short_term_memories().save(memory)
    for _ in range(RECENT_TURNS - session.memory_turns().current_turn(GEN)):
        session.memory_turns().advance_turn(GEN)


class TestMemoryWritingOnThreadsIntoSqliteBeingStore:
    """run と同じく SqliteBeingStore の上で、範囲が埋まった書き起こしを裏のスレッドで書き、本線で保存先に入れることを保証する (#2499)。"""

    def test_filled_range_is_written_on_another_thread_and_stored_in_the_sqlite_file(self, tmp_path: Path) -> None:
        """短期記憶の範囲 (RECENT_TURNS = 20 ターン) を埋めてターンを終え、待って入れると、書き手は本線と別のスレッドで呼ばれ、written_turn=20 のエピソードが SQLite のファイルに残り、書き起こしの失敗は無い。"""
        path = tmp_path / "beings.sqlite"
        store = SqliteBeingStore.create(path)
        store.add_being(
            Being(
                being_id=GEN,
                persona=Persona(name="ゲン"),
                attachment=BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村"),
            )
        )
        writing = MemoryWritingOnThreads(wait_limit_seconds=2.0)
        scope = BeingScope(store, writing.handoff)
        episode_writer = _ThreadNotingWriter()
        writing.write_with(backstory_writer=ScriptedBackstoryWriter(), episode_writer=episode_writer, scope=scope)
        try:
            scope.run(_fill_recent_turns)
            EndBeingTurn(scope).execute(EndBeingTurnCommand(GEN))

            assert writing.finish(GEN) is True
            assert len(scope.run(lambda session: session.episodes().list_by_being(GEN))) == 1
            assert writing.failures() == {}
        finally:
            writing.shutdown()
            store.close()

        assert episode_writer.threads and get_ident() not in episode_writer.threads
        reopened = SqliteBeingStore.open(path)
        try:
            [episode] = reopened.session().episodes().list_by_being(GEN)
        finally:
            reopened.close()
        assert episode.written_turn == 20 and "ターン 10 の出来事" in episode.body


class TestMemoryWritingOnThreads:
    """MemoryWritingOnThreads が、範囲が埋まったいきさつとエピソードを裏で書き、頼まれたときに記憶に入れることを保証する。"""

    def test_filled_range_is_written_and_taken_in_when_finishing(self) -> None:
        """ターン 20 で範囲が埋まると、裏でターン 10 までのいきさつとエピソードを書き、待って入れると両方が記憶にある。"""
        gen = _Gen(ScriptedEpisodeWriter())
        try:
            gen.end_turn.execute(EndBeingTurnCommand(GEN))

            assert gen.writing.finish(GEN) is True

            [backstory] = gen.memories.get(GEN).backstories
            assert (backstory.until_turn, gen.backstory_writer.written) == (10, [10])
            [episode] = gen.episodes.list_by_being(GEN)
            assert episode.environment_name == "廃坑の山村" and "ターン 10 の出来事" in episode.body
            assert gen.writing.failures() == {}
        finally:
            gen.writing.shutdown()

    def test_taking_in_without_waiting_brings_only_what_has_finished(self) -> None:
        """書きかけのあいだに入れるよう頼んでも何も入らず、書き終わったあとに頼むと入る。行動を選ぶ入口は待たない。"""
        release = Event()
        gen = _Gen(_BlockedWriter(release))
        try:
            gen.end_turn.execute(EndBeingTurnCommand(GEN))
            gen.writing.take_in_finished(GEN)
            assert gen.episodes.list_by_being(GEN) == ()

            release.set()
            deadline = monotonic() + 2
            while not gen.episodes.list_by_being(GEN) and monotonic() < deadline:
                gen.writing.take_in_finished(GEN)
                sleep(0.01)

            assert len(gen.episodes.list_by_being(GEN)) == 1
        finally:
            release.set()
            gen.writing.shutdown()

    def test_failed_writer_is_counted_and_finishing_still_returns(self) -> None:
        """エピソードの書き手が LLM から使える返事を得られないと、いきさつは入り、エピソードは入らず、落ちた数が理由ごとに残り、止まらない。"""
        gen = _Gen(_FailingWriter())
        try:
            gen.end_turn.execute(EndBeingTurnCommand(GEN))

            assert gen.writing.finish(GEN) is True

            assert len(gen.memories.get(GEN).backstories) == 1
            assert gen.episodes.list_by_being(GEN) == ()
            assert gen.writing.failures() == {"handler_failed": 1}
        finally:
            gen.writing.shutdown()

    def test_writing_past_the_wait_limit_is_reported(self) -> None:
        """書き手が上限の時間を過ぎても返らなければ、待つのをやめて False を返し、待ちきれなかったことを数える。"""
        release = Event()
        gen = _Gen(_BlockedWriter(release), wait_limit_seconds=0.05)
        try:
            gen.end_turn.execute(EndBeingTurnCommand(GEN))

            assert gen.writing.finish(GEN) is False
            assert gen.writing.failures() == {"wait_limit_passed": 1}
        finally:
            release.set()
            gen.writing.shutdown()

    def test_writing_finished_after_the_wait_limit_is_taken_in_on_shutdown(self) -> None:
        """待ちきれなかった書き起こしも、止めるまでに書き終われば記憶に入る。書いたエピソードを捨てない。"""
        release = Event()
        gen = _Gen(_BlockedWriter(release), wait_limit_seconds=0.05)
        try:
            gen.end_turn.execute(EndBeingTurnCommand(GEN))
            assert gen.writing.finish(GEN) is False
            release.set()
        finally:
            release.set()
            gen.writing.shutdown()

        assert len(gen.episodes.list_by_being(GEN)) == 1

    def test_late_range_already_written_on_leaving_is_dropped_and_counted(self) -> None:
        """待ちきれないあいだにターン 20 まで離れるときに書いていれば、遅れて書き終わったターン 10 までの範囲は入れず、ゲンの分として 1 つ数える。"""
        release = Event()
        gen = _Gen(_BlockedWriter(release), wait_limit_seconds=0.05)
        try:
            gen.end_turn.execute(EndBeingTurnCommand(GEN))
            assert gen.writing.finish(GEN) is False
            memory = gen.memories.get(GEN)
            memory.mark_written_in_episodes(TurnSpan(first_turn=1, until_turn=20))
            gen.memories.save(memory)
            release.set()
        finally:
            release.set()
            gen.writing.shutdown()

        assert gen.episodes.list_by_being(GEN) == ()
        assert gen.writing.already_written_ranges() == {GEN: 1}

    def test_taking_in_brings_only_the_asking_beings_writing(self) -> None:
        """ゲンの書き起こしが書き終わっていても、別の Being が入れるよう頼んだときには入らない。"""
        gen = _Gen(ScriptedEpisodeWriter())
        try:
            gen.end_turn.execute(EndBeingTurnCommand(GEN))
            assert gen.writing.finish(BeingId("sayo")) is True
            gen.writing.take_in_finished(BeingId("sayo"))
            assert gen.episodes.list_by_being(GEN) == ()

            assert gen.writing.finish(GEN) is True
            assert len(gen.episodes.list_by_being(GEN)) == 1
        finally:
            gen.writing.shutdown()

    def test_backstory_without_a_usable_reply_is_counted(self) -> None:
        """いきさつの書き手が LLM から使える返事を得られないと、エピソードだけが入り、落ちた数が残り、止まらない。"""
        gen = _Gen(ScriptedEpisodeWriter(), backstory_writer=_FailingBackstoryWriter())
        try:
            gen.end_turn.execute(EndBeingTurnCommand(GEN))

            assert gen.writing.finish(GEN) is True

            assert (gen.memories.get(GEN).backstories, len(gen.episodes.list_by_being(GEN))) == ((), 1)
            assert gen.writing.failures() == {"handler_failed": 1}
        finally:
            gen.writing.shutdown()

    def test_writing_refused_for_payment_is_counted_apart(self) -> None:
        """いきさつとエピソードの書き手がどちらも支払いを理由に断られると、handler_failed ではなく payment_refused として 2 件数え、止まらない (D2761)。"""
        gen = _Gen(_RefusedForPaymentWriter(), backstory_writer=_RefusedForPaymentBackstoryWriter())
        try:
            gen.end_turn.execute(EndBeingTurnCommand(GEN))

            assert gen.writing.finish(GEN) is True

            assert gen.writing.failures() == {"payment_refused": 2}
        finally:
            gen.writing.shutdown()

    def test_work_refused_or_abandoned_is_counted_without_stopping(self) -> None:
        """仕事の上限 1 を超えて断ったエピソードは capacity、止めるまでに書き終わらなかったいきさつは shutdown_timeout、止めたあとの仕事は shutdown として数え、どれも例外を投げない。"""
        release = Event()
        gen = _Gen(
            ScriptedEpisodeWriter(),
            backstory_writer=_BlockedBackstoryWriter(release),
            wait_limit_seconds=0.05,
            max_pending=1,
        )
        try:
            gen.end_turn.execute(EndBeingTurnCommand(GEN))
            assert gen.writing.failures() == {"capacity": 1}

            gen.writing.shutdown()
            assert gen.writing.failures() == {"capacity": 1, "shutdown_timeout": 1}

            for _ in range(30 - gen.clock.current_turn(GEN)):
                gen.clock.advance_turn(GEN)
            gen.end_turn.execute(EndBeingTurnCommand(GEN))
            gen.writing.take_in_finished(GEN)
            assert gen.writing.failures() == {"capacity": 1, "shutdown_timeout": 1, "shutdown": 1}
        finally:
            release.set()

    def test_second_backstory_of_the_same_range_is_counted_as_stale(self) -> None:
        """ターン 10 までのいきさつが遅れ、ターン 30 で同じ範囲をもう一度頼んだあとに両方が届くと、1 つ目が入り、2 つ目は stale_backstory と数えて止まらない。LLM が遅いだけで、記憶は欠けないため。"""
        release = Event()
        gen = _Gen(ScriptedEpisodeWriter(), backstory_writer=_BlockedBackstoryWriter(release))
        try:
            gen.end_turn.execute(EndBeingTurnCommand(GEN))
            for _ in range(30 - gen.clock.current_turn(GEN)):
                gen.clock.advance_turn(GEN)
            gen.end_turn.execute(EndBeingTurnCommand(GEN))
            release.set()

            assert gen.writing.finish(GEN) is True

            assert [backstory.until_turn for backstory in gen.memories.get(GEN).backstories] == [10]
            assert gen.writing.failures() == {"stale_backstory": 1}
        finally:
            release.set()
            gen.writing.shutdown()

    @pytest.mark.parametrize("limit", [-1.0, math.inf, math.nan])
    def test_wait_limit_must_be_a_finite_number_not_below_zero(self, limit: float) -> None:
        """待つ上限が負・無限・数でないときは、組み立てのときに ValueError で断る。環境を離れるときまで気づかないことを避ける。"""
        with pytest.raises(ValueError):
            MemoryWritingOnThreads(wait_limit_seconds=limit)


def _take_in(writing: MemoryWritingOnThreads, being_id: BeingId) -> None:
    writing.take_in_finished(being_id)


def _finish(writing: MemoryWritingOnThreads, being_id: BeingId) -> None:
    writing.finish(being_id)


def _shut_down(writing: MemoryWritingOnThreads, being_id: BeingId) -> None:
    writing.shutdown()


class TestDefectsInMemoryWriting:
    """MemoryWritingOnThreads が、裏の書き起こしで起きたこちらのコードの不具合を数えて続けず、次に呼ばれた所で投げることを保証する (#2563)。"""

    @pytest.mark.parametrize("touch", [_take_in, _finish, _shut_down])
    @pytest.mark.parametrize("being_id", [GEN, BeingId("sayo")], ids=["own", "another"])
    def test_defect_of_a_writer_is_raised_wherever_the_play_touches_next(self, touch: Any, being_id: BeingId) -> None:
        """書き手が不具合で落ちても、ターンを終える所では何も投げず、入れる・待つ・止めるのどれを次に呼んでも投げる。ほかの Being の分を頼んだときも投げる。"""
        gen = _Gen(_BrokenWriter())
        gen.end_turn.execute(EndBeingTurnCommand(GEN))
        assert gen.writing._executor.wait_for(GEN.value, timeout=2)

        with pytest.raises(
            MemoryWritingDefect,
            match=r"^WriteEpisodesHandler handler_failed \(ShortTermMemoryRangeFilledEvent\): KeyError: 'a bug in our code'$",
        ) as raised:
            touch(gen.writing, being_id)

        assert isinstance(raised.value.__cause__, KeyError)
        assert gen.writing.failures() == {}

    def test_material_that_cannot_be_prepared_is_a_defect(self) -> None:
        """どの環境にもいない Being の範囲が埋まると、書き起こしの材料を用意できないので、書き手を呼ばずに不具合として投げる。"""
        episode_writer = ScriptedEpisodeWriter()
        gen = _Gen(episode_writer, attached=False)
        gen.end_turn.execute(EndBeingTurnCommand(GEN))

        with pytest.raises(MemoryWritingDefect, match="WriteBackstoryHandler prepare_failed"):
            gen.writing.finish(GEN)

        assert (episode_writer.written, gen.backstory_writer.written) == ([], [])

    @pytest.mark.parametrize("handler", [WriteEpisodesHandler, WriteBackstoryHandler])
    def test_defect_while_taking_in_is_raised_after_the_rest_is_in_memory(
        self, handler: type, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """いきさつとエピソードの片方を記憶に入れる所が落ちると、もう片方を入れてから、その場で投げる。書き終わったものを道連れにしない。"""

        def broken(self: object, result: object) -> None:
            raise KeyError("a bug in our code")

        monkeypatch.setattr(handler, "apply", broken)
        gen = _Gen(ScriptedEpisodeWriter())
        gen.end_turn.execute(EndBeingTurnCommand(GEN))

        with pytest.raises(MemoryWritingDefect, match=f"{handler.__name__} application_failed"):
            gen.writing.finish(GEN)

        taken_in = (len(gen.memories.get(GEN).backstories), len(gen.episodes.list_by_being(GEN)))
        assert taken_in == ((1, 0) if handler is WriteEpisodesHandler else (0, 1))

    def test_work_that_cannot_be_handed_over_is_a_defect(self) -> None:
        """書き起こしの仕事を裏のスレッドに渡す所が落ちても、ターンを終える所では投げず、次に入れるときに投げる。"""
        gen = _Gen(ScriptedEpisodeWriter())
        gen.writing._executor._pool.shutdown()
        gen.end_turn.execute(EndBeingTurnCommand(GEN))

        with pytest.raises(MemoryWritingDefect, match="submit_failed .*RuntimeError: cannot schedule new futures"):
            gen.writing.take_in_finished(GEN)

    def test_every_defect_is_logged_and_the_first_is_raised(self, caplog: pytest.LogCaptureFixture) -> None:
        """不具合が 2 つあると、投げるのは最初の 1 つで、error ログには 2 つとも元の例外つきで残る。"""
        with caplog.at_level(logging.ERROR):
            gen = _Gen(ScriptedEpisodeWriter(), attached=False)
            gen.end_turn.execute(EndBeingTurnCommand(GEN))

        with pytest.raises(MemoryWritingDefect, match="WriteBackstoryHandler"):
            gen.writing.shutdown()

        logged = [record for record in caplog.records if "hit a defect" in record.getMessage()]
        assert [record.getMessage().split(": ")[1].split(" ")[0] for record in logged] == [
            "WriteBackstoryHandler",
            "WriteEpisodesHandler",
        ]
        assert all(record.exc_info for record in logged)
