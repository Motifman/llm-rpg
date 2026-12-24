from __future__ import annotations

from dataclasses import dataclass

import pytest

from ai_rpg_world.being.application.being_store import BeingScope
from ai_rpg_world.being.application.episode_writing import AddEpisodesToMemory, AddEpisodesToMemoryCommand
from ai_rpg_world.being.application.leave_environment import EnvironmentLeft, LeaveEnvironment, LeaveEnvironmentCommand
from ai_rpg_world.being.application.memory_writing_in_background import MemoryWritingInBackground
from ai_rpg_world.being.application.write_episodes_on_leaving import WriteEpisodesOnLeaving
from ai_rpg_world.being.application.writing_circumstances import CircumstancesOfBeings
from ai_rpg_world.being.contract import UNKNOWN, Observation, ObservedTime, SeenOrHeard
from ai_rpg_world.being.domain.being import Being
from ai_rpg_world.being.domain.being_attachment import BeingAttachment
from ai_rpg_world.being.domain.being_exceptions import BeingNotAttachedException
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode import EpisodeIndex
from ai_rpg_world.being.domain.episode_writer import EpisodeContent, EpisodeContents, EpisodeWritingGotNoUsableReply
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.being.domain.short_term_memory import Backstory, ShortTermMemory, ShortTermMemoryRangeFilledEvent
from ai_rpg_world.being.infrastructure.in_memory_being_repository import InMemoryBeingRepository
from ai_rpg_world.being.infrastructure.in_memory_episode_repository import InMemoryEpisodeRepository
from ai_rpg_world.being.infrastructure.in_memory_memory_turn_clock import InMemoryMemoryTurnClock
from ai_rpg_world.being.infrastructure.in_memory_short_term_memory_repository import (
    InMemoryShortTermMemoryRepository,
)
from ai_rpg_world.being.infrastructure.persistence.sqlite_being_store import SqliteBeingStore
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


class _Background(MemoryWritingInBackground):
    """待つよう頼まれた順を ``steps`` に残し、決めた答えを返す。"""

    def __init__(self, steps: list[str], *, finished: bool) -> None:
        self._steps = steps
        self._finished = finished

    def take_in_finished(self, being_id: BeingId) -> None:
        raise AssertionError("離れるときは書きかけを待つ")

    def finish(self, being_id: BeingId) -> bool:
        self._steps.append(f"finish {being_id.value}")
        return self._finished


class _RecordingWriter(ScriptedEpisodeWriter):
    def __init__(self, steps: list[str]) -> None:
        super().__init__()
        self._steps = steps

    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        self._steps.append("write")
        return super().write(persona=persona, persona_text=persona_text, events_text=events_text)


@dataclass(frozen=True)
class _Leaving:
    steps: list[str]
    writer: _RecordingWriter
    episodes: InMemoryEpisodeRepository
    left: EnvironmentLeft
    beings: InMemoryBeingRepository
    memories: InMemoryShortTermMemoryRepository


def _leave(*, finished: bool) -> _Leaving:
    steps: list[str] = []
    beings = InMemoryBeingRepository()
    beings.add_if_absent(
        Being(
            being_id=GEN,
            persona=Persona(name="ゲン"),
            attachment=BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村"),
        )
    )
    memories = InMemoryShortTermMemoryRepository(handoff=discard_events)
    memory = ShortTermMemory.empty(GEN)
    memory.perceive(_seen("鐘が鳴った"), current_turn=2)
    memories.save(memory)
    clock = InMemoryMemoryTurnClock()
    for _ in range(3 - clock.current_turn(GEN)):
        clock.advance_turn(GEN)
    writer = _RecordingWriter(steps)
    episodes = InMemoryEpisodeRepository(handoff=discard_events)
    left = LeaveEnvironment(
        scope=in_memory_being_scope(beings=beings, short_term_memories=memories, episodes=episodes, memory_turns=clock),
        writing_in_background=_Background(steps, finished=finished),
        write_episodes=WriteEpisodesOnLeaving(
            in_memory_being_scope(beings=beings, short_term_memories=memories, episodes=episodes, memory_turns=clock),
            writer,
        ),
    ).execute(LeaveEnvironmentCommand(GEN))
    return _Leaving(steps, writer, episodes, left, beings, memories)


class TestLeaveEnvironment:
    """LeaveEnvironment が、裏の書き起こしを待ってから、まだまとめていない出来事をエピソードにすることを保証する。"""

    def test_waits_for_the_background_before_writing_the_rest(self) -> None:
        """離れるときは、裏の書き起こしを待ってから残りを書く。待たずに書くと、裏で書いた範囲と残りの境目がずれる。"""
        assert _leave(finished=True).steps == ["finish gen", "write"]

    def test_rest_is_written_as_the_being_in_the_environment_at_the_current_turn(self) -> None:
        """残りの出来事は、ゲンの【ペルソナ】の文で書き、廃坑の山村のエピソードとして記憶の時計のターン 3 で残る。"""
        leaving = _leave(finished=True)

        [(persona_text, events_text)] = leaving.writer.written
        assert persona_text == "あなたはゲン。" and "鐘が鳴った" in events_text
        [episode] = leaving.episodes.list_by_being(GEN)
        assert (episode.environment_name, episode.written_turn) == ("廃坑の山村", 3)

    def test_unfinished_background_is_reported(self) -> None:
        """上限の時間までに裏の書き起こしが終わらなければ、残りは書いたうえで、終わらなかったことを返す。"""
        leaving = _leave(finished=False)

        assert leaving.left.background_finished is False
        assert len(leaving.episodes.list_by_being(GEN)) == 1


class TestLeavingDetachesTheBeing:
    """LeaveEnvironment が、エピソードを書いたあとに Being を環境から外し、出来事に印を付けることを保証する (#2296)。"""

    def test_being_is_detached_after_leaving(self) -> None:
        """離れたあとのゲンはどの環境にも入っておらず、いまの環境の名前を問うと BeingNotAttachedException を投げる。"""
        leaving = _leave(finished=True)

        gen = leaving.beings.get(GEN)
        assert gen.attachment is None
        with pytest.raises(BeingNotAttachedException):
            gen.current_environment_name()

    def test_written_events_stay_as_events_with_a_mark(self) -> None:
        """ターン 3 に届いた「鐘が鳴った」はエピソードに書かれたあとも短期記憶に残り、印は 3 になる。"""
        leaving = _leave(finished=True)

        memory = leaving.memories.get(GEN)
        assert [e.turn for e in memory.experiences] == [3]
        assert memory.written_in_episodes_until == 3
        assert leaving.left.episodes.written_in_episodes_until == 3

    def test_failed_writing_leaves_no_mark_and_keeps_the_being_inside(self) -> None:
        """書き手が例外を投げると、例外がそのまま上がり、印は付かず、ゲンは廃坑の山村に入ったまま。"""
        beings = InMemoryBeingRepository()
        beings.add_if_absent(
            Being(
                being_id=GEN,
                persona=Persona(name="ゲン"),
                attachment=BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村"),
            )
        )
        memories = InMemoryShortTermMemoryRepository(handoff=discard_events)
        memory = ShortTermMemory.empty(GEN)
        memory.perceive(_seen("鐘が鳴った"), current_turn=2)
        memories.save(memory)
        scope = in_memory_being_scope(beings=beings, short_term_memories=memories)
        leave = LeaveEnvironment(
            scope=scope,
            writing_in_background=_Background([], finished=True),
            write_episodes=WriteEpisodesOnLeaving(scope, _FailingWriter()),
        )

        with pytest.raises(RuntimeError, match="writer is down"):
            leave.execute(LeaveEnvironmentCommand(GEN))

        assert memories.get(GEN).written_in_episodes_until is None
        assert beings.get(GEN).current_environment_name() == "廃坑の山村"


class _FailingWriter:
    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        raise RuntimeError("writer is down")


class _CallFailingWriter:
    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        raise EpisodeWritingGotNoUsableReply("LlmApiCallException: Missing message content from aux JSON completion")


class TestLeavingWhenTheWritingCallFails:
    """LeaveEnvironment が、書き起こしの LLM の呼び出しの失敗だけは受け止めて、印を進めずに Being を外すことを保証する (#2560)。"""

    def _leave(self) -> tuple[EnvironmentLeft, InMemoryBeingRepository, InMemoryShortTermMemoryRepository]:
        beings = InMemoryBeingRepository()
        beings.add_if_absent(
            Being(
                being_id=GEN,
                persona=Persona(name="ゲン"),
                attachment=BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村"),
            )
        )
        memories = InMemoryShortTermMemoryRepository(handoff=discard_events)
        memory = ShortTermMemory.empty(GEN)
        memory.perceive(_seen("鐘が鳴った"), current_turn=2)
        memories.save(memory)
        scope = in_memory_being_scope(beings=beings, short_term_memories=memories)
        left = LeaveEnvironment(
            scope=scope,
            writing_in_background=_Background([], finished=True),
            write_episodes=WriteEpisodesOnLeaving(scope, _CallFailingWriter()),
        ).execute(LeaveEnvironmentCommand(GEN))
        return left, beings, memories

    def test_being_is_detached_with_the_reason_the_episodes_were_not_written(self) -> None:
        """呼び出しが失敗しても例外は上がらず、ゲンは環境から外れ、書けなかった理由に失敗の文が残る。"""
        left, beings, _ = self._leave()

        assert beings.get(GEN).attachment is None
        assert left.episodes.not_written_because == (
            "LlmApiCallException: Missing message content from aux JSON completion"
        )

    def test_unwritten_events_stay_without_a_mark(self) -> None:
        """「鐘が鳴った」は短期記憶に残ったまま印が付かず、まだまとめていない 1 件として返る。次に離れるときに書き直せる。"""
        left, _, memories = self._leave()

        memory = memories.get(GEN)
        assert memory.written_in_episodes_until is None
        assert len(memory.unsummarized()) == 1
        assert (left.episodes.experience_count, left.episodes.result, left.episodes.written_in_episodes_until) == (
            1,
            None,
            None,
        )


class TestGensFirstMoveAfterLeaving:
    """離れる直前の観測と、入り直したあとの最初の 1 手が同じターンに混ざらず、どちらもエピソードに書かれることを保証する (#2296)。"""

    def test_bell_after_the_last_move_and_the_first_move_elsewhere_are_both_written(self) -> None:
        """ゲンがターン 5 に行動し、6 に鐘を聞いて離れると、記憶のターンは 6 に進み、別の環境の最初の行動は 7 になって、次に離れたときに書かれる。"""
        beings = InMemoryBeingRepository()
        beings.add_if_absent(
            Being(
                being_id=GEN,
                persona=Persona(name="ゲン"),
                attachment=BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村"),
            )
        )
        memories = InMemoryShortTermMemoryRepository(handoff=discard_events)
        clock = InMemoryMemoryTurnClock()
        for _ in range(5 - clock.current_turn(GEN)):
            clock.advance_turn(GEN)
        memory = ShortTermMemory.empty(GEN)
        memory.perceive(_seen("坑道で鍵を拾った"), current_turn=4)
        memory.perceive(_seen("鐘が鳴った"), current_turn=5)
        memories.save(memory)
        writer = _RecordingWriter([])
        scope = in_memory_being_scope(beings=beings, short_term_memories=memories, memory_turns=clock)
        leave = LeaveEnvironment(
            scope=scope,
            writing_in_background=_Background([], finished=True),
            write_episodes=WriteEpisodesOnLeaving(scope, writer),
        )

        leave.execute(LeaveEnvironmentCommand(GEN))
        gen = beings.get(GEN)
        gen.attach(BeingAttachment(environment_id="island#1", environment_name="遭難の島"))
        beings.save(gen)
        first_move_turn = clock.advance_turn(GEN)
        memory = memories.get(GEN)
        memory.perceive(_seen("浜に流木があった"), current_turn=first_move_turn)
        memories.save(memory)
        leave.execute(LeaveEnvironmentCommand(GEN))

        assert first_move_turn == 7
        first, second = (events_text for _, events_text in writer.written)
        assert "鐘が鳴った" in first and "浜に流木があった" not in first
        assert "浜に流木があった" in second and "鐘が鳴った" not in second


class _WriterWatchingTheStore(ScriptedEpisodeWriter):
    """書くときに、Being の保存先の範囲が開いているかを覚える。"""

    def __init__(self, store: SqliteBeingStore) -> None:
        super().__init__()
        self._store = store
        self.in_range: list[bool] = []

    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        self.in_range.append(self._store._connection.in_transaction)
        return super().write(persona=persona, persona_text=persona_text, events_text=events_text)


class TestLeavingWithTheStore:
    """離れるとき、書き手を待つあいだ範囲を開かず、書いたあとに印と外れることが保存先に残ることを保証する (#2346)。"""

    def test_writer_is_called_outside_the_range_and_the_leaving_is_stored(self) -> None:
        """廃坑の山村で鐘を聞いたゲンが離れると、書き手は範囲の外で呼ばれ、次の範囲ではゲンは環境から外れ、エピソードが 1 件あり、印が付いている。"""
        store = SqliteBeingStore.create(":memory:")
        store.add_being(
            Being(
                being_id=GEN,
                persona=Persona(name="ゲン"),
                attachment=BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村"),
            )
        )
        scope = BeingScope(store, discard_events)
        scope.run(lambda s: s.short_term_memories().get(GEN).perceive(_seen("鐘が鳴った"), current_turn=2))
        writer = _WriterWatchingTheStore(store)

        LeaveEnvironment(
            scope=scope,
            writing_in_background=_Background([], finished=True),
            write_episodes=WriteEpisodesOnLeaving(scope, writer),
        ).execute(LeaveEnvironmentCommand(GEN))

        attachment, episodes, mark = scope.run(
            lambda s: (
                s.beings().get(GEN).attachment,
                len(s.episodes().list_by_being(GEN)),
                s.short_term_memories().get(GEN).written_in_episodes_until,
            )
        )
        assert writer.in_range == [False]
        assert (attachment, episodes, mark) == (None, 1, 3)


class _BackstoryFinishedEpisodesStillWriting(MemoryWritingInBackground):
    """離れるときの待ちが切れる前に、同じ範囲のいきさつだけが書き終わって反映される裏の書き起こし。"""

    def __init__(self, memories: InMemoryShortTermMemoryRepository, backstory: Backstory) -> None:
        self._memories = memories
        self._backstory = backstory

    def take_in_finished(self, being_id: BeingId) -> None:
        raise AssertionError("離れるときは書きかけを待つ")

    def finish(self, being_id: BeingId) -> bool:
        memory = self._memories.get(being_id)
        memory.add_backstory(self._backstory)
        memory.clear_events()
        self._memories.save(memory)
        return False


class TestEpisodesFinishedAfterLeaving:
    """離れるときにまだ書いていた範囲のエピソードが、離れたあとに届いても捨てられずに記憶に入ることを保証する (design_decisions D2417)。"""

    def test_range_folded_into_a_backstory_before_leaving_is_kept_when_its_episodes_arrive_late(self) -> None:
        """ゲンがターン 1〜20 を過ごし、ターン 10 までの範囲のいきさつだけが離れる前に反映され、エピソードは離れたあとに届く。離れるときは出来事10〜20 を書き、遅れたエピソードは出来事1〜9 を持つまま記憶に入る。"""
        beings = InMemoryBeingRepository()
        beings.add_if_absent(
            Being(
                being_id=GEN,
                persona=Persona(name="ゲン"),
                attachment=BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村"),
            )
        )
        memories = InMemoryShortTermMemoryRepository(handoff=discard_events)
        episodes = InMemoryEpisodeRepository(handoff=discard_events)
        clock = InMemoryMemoryTurnClock()
        for _ in range(20 - clock.current_turn(GEN)):
            clock.advance_turn(GEN)
        memory = ShortTermMemory.empty(GEN)
        for turn in range(1, 21):
            memory.perceive(_seen(f"出来事{turn}"), current_turn=turn)
            memory.end_turn(turn=turn)
        [filled] = [e for e in memory.get_events() if isinstance(e, ShortTermMemoryRangeFilledEvent)]
        memory.clear_events()
        memories.save(memory)

        def scope() -> BeingScope:
            return in_memory_being_scope(
                beings=beings, short_term_memories=memories, episodes=episodes, memory_turns=clock
            )

        writer = ScriptedEpisodeWriter()
        LeaveEnvironment(
            scope=scope(),
            writing_in_background=_BackstoryFinishedEpisodesStillWriting(
                memories, Backstory(flow="坑道を歩いていた", mood="", written_turn=20, until_turn=filled.until_turn)
            ),
            write_episodes=WriteEpisodesOnLeaving(scope(), writer),
        ).execute(LeaveEnvironmentCommand(GEN))
        late = scope().run(
            lambda s: AddEpisodesToMemory(s.episodes(), s.short_term_memories()).add(
                AddEpisodesToMemoryCommand(
                    being_id=GEN,
                    contents=EpisodeContents(
                        contents=(
                            EpisodeContent(
                                index=EpisodeIndex(summary="遅れた範囲", recall_when="昔を振り返るとき"),
                                body="出来事1から9",
                            ),
                        )
                    ),
                    environment_name="廃坑の山村",
                    written_turn=20,
                    written_span=filled.span_to_write_in_episodes,
                    written_in_background=True,
                )
            )
        )

        [(_, on_leaving)] = writer.written
        assert "出来事10" in on_leaving and "出来事9" not in on_leaving
        assert (late.already_written, len(late.written)) == (False, 1)
        assert "遅れた範囲" in [e.index.summary for e in episodes.list_by_being(GEN)]

    def test_range_dropped_at_the_limit_before_leaving_is_kept_when_its_episodes_arrive_late(self) -> None:
        """ゲンがターン 1〜40 を過ごし、いきさつが一度も届かないまま上限でターン 10 までが外れる。離れるときは出来事10 以降を書き、ターン 10 までの範囲の遅れたエピソードは捨てられずに記憶に入る (design_decisions D2417)。"""
        beings = InMemoryBeingRepository()
        beings.add_if_absent(
            Being(
                being_id=GEN,
                persona=Persona(name="ゲン"),
                attachment=BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村"),
            )
        )
        memories = InMemoryShortTermMemoryRepository(handoff=discard_events)
        episodes = InMemoryEpisodeRepository(handoff=discard_events)
        clock = InMemoryMemoryTurnClock()
        for _ in range(40 - clock.current_turn(GEN)):
            clock.advance_turn(GEN)
        memory = ShortTermMemory.empty(GEN)
        for turn in range(1, 41):
            memory.perceive(_seen(f"出来事{turn}"), current_turn=turn)
            memory.end_turn(turn=turn)
        first_filled = next(e for e in memory.get_events() if isinstance(e, ShortTermMemoryRangeFilledEvent))
        memory.clear_events()
        memories.save(memory)
        assert first_filled.until_turn == 10 and memory.recent_from == 11

        def scope() -> BeingScope:
            return in_memory_being_scope(
                beings=beings, short_term_memories=memories, episodes=episodes, memory_turns=clock
            )

        writer = ScriptedEpisodeWriter()
        LeaveEnvironment(
            scope=scope(),
            writing_in_background=_Background([], finished=False),
            write_episodes=WriteEpisodesOnLeaving(scope(), writer),
        ).execute(LeaveEnvironmentCommand(GEN))
        late = scope().run(
            lambda s: AddEpisodesToMemory(s.episodes(), s.short_term_memories()).add(
                AddEpisodesToMemoryCommand(
                    being_id=GEN,
                    contents=EpisodeContents(
                        contents=(
                            EpisodeContent(
                                index=EpisodeIndex(summary="上限で外れた範囲", recall_when="昔を振り返るとき"),
                                body="出来事1から9",
                            ),
                        )
                    ),
                    environment_name="廃坑の山村",
                    written_turn=20,
                    written_span=first_filled.span_to_write_in_episodes,
                    written_in_background=True,
                )
            )
        )

        [(_, on_leaving)] = writer.written
        assert "出来事10" in on_leaving and "出来事9\n" not in on_leaving + "\n"
        assert (late.already_written, len(late.written)) == (False, 1)
