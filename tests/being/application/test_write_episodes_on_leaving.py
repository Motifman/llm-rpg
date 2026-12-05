from __future__ import annotations

from ai_rpg_world.being.application.episode_writing import AddEpisodesToMemory, AddEpisodesToMemoryCommand
from ai_rpg_world.being.application.write_episodes_on_leaving import (
    WriteEpisodesOnLeaving,
    WriteEpisodesOnLeavingCommand,
)
from ai_rpg_world.being.contract import (
    UNKNOWN,
    ActionTaken,
    AgentMove,
    Observation,
    ObservedTime,
    OwnAction,
    SeenOrHeard,
)
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode import EpisodeIndex
from ai_rpg_world.being.domain.episode_writer import EpisodeContent, EpisodeContents, EpisodeWriter
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.being.domain.short_term_memory import AttemptTaken, Backstory, ShortTermMemory
from ai_rpg_world.being.domain.turns_written_in_episodes import TurnSpan, TurnsWrittenInEpisodes
from ai_rpg_world.being.infrastructure.in_memory_episode_repository import InMemoryEpisodeRepository
from ai_rpg_world.being.infrastructure.in_memory_short_term_memory_repository import (
    InMemoryShortTermMemoryRepository,
)
from tests.event_handoff_helpers import discard_events
from tests.support.being_scope import in_memory_being_scope

ADA = BeingId("being_p1")
CONTENTS = EpisodeContents(
    contents=(
        EpisodeContent(index=EpisodeIndex(summary="鐘の記憶", recall_when="鐘の話が出たとき"), body="鐘が鳴った。"),
    )
)


def _observation(body: str, *, own: bool = False) -> Observation:
    return Observation(
        body=body,
        route=OwnAction() if own else SeenOrHeard(),
        time=ObservedTime(display="1日目 朝"),
        subject_is_self=own,
        subject_name=UNKNOWN,
        source=UNKNOWN,
        place=UNKNOWN,
        addressed_to_self=UNKNOWN,
    )


class _Writer(EpisodeWriter):
    def __init__(self) -> None:
        self.events_texts: list[str] = []

    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        self.events_texts.append(events_text)
        return CONTENTS


def _remembered_turns(last_turn: int) -> InMemoryShortTermMemoryRepository:
    """ターンごとに「ターン N の出来事」を 1 つ見た短期記憶を保存する。"""
    store = InMemoryShortTermMemoryRepository(handoff=discard_events)
    memory = ShortTermMemory.empty(ADA)
    for turn in range(1, last_turn + 1):
        memory.perceive(_observation(f"ターン {turn} の出来事"), current_turn=turn - 1)
    store.save(memory)
    return store


def _command() -> WriteEpisodesOnLeavingCommand:
    return WriteEpisodesOnLeavingCommand(
        being_id=ADA,
        persona=Persona(name="エイダ"),
        persona_text="慎重",
        environment_name="廃坑の山村",
        written_turn=25,
    )


class TestWriteEpisodesOnLeaving:
    """WriteEpisodesOnLeaving が、範囲が埋まったときにまとめていない出来事からエピソードを書き、記憶に加えることを保証する (design_decisions D1824-23)。"""

    def test_writes_events_after_the_range_written_in_the_background(self) -> None:
        """範囲 (ターン 10 まで) のエピソードを裏で書き終えていれば、書き手にはターン 11 から 21 の出来事だけを渡し、書いた中身を環境と書いたターンを付けて記憶に加える。"""
        store = _remembered_turns(21)
        memory = store.get(ADA)
        memory.end_turn(turn=20)
        memory.mark_written_in_episodes(TurnSpan(first_turn=1, until_turn=10))
        store.save(memory)
        writer = _Writer()
        episodes = InMemoryEpisodeRepository(handoff=discard_events)

        outcome = WriteEpisodesOnLeaving(
            in_memory_being_scope(short_term_memories=store, episodes=episodes), writer
        ).execute(_command())

        (events_text,) = writer.events_texts
        assert events_text.splitlines() == [f"- [1日目 朝] ターン {turn} の出来事" for turn in range(11, 22)]
        assert (outcome.experience_count, outcome.awaited_until_turn) == (11, 10)
        assert outcome.result is not None
        (written,) = episodes.list_by_being(ADA)
        assert (written.environment_name, written.written_turn, written.index.summary) == ("廃坑の山村", 25, "鐘の記憶")

    def test_nothing_to_write_does_not_call_the_writer(self) -> None:
        """まとめていない出来事が行にならない (結果を待っている 1 手だけの) ときは、書き手を呼ばず、結果は無しで出来事の数だけ返す。"""
        store = InMemoryShortTermMemoryRepository(handoff=discard_events)
        memory = ShortTermMemory.empty(ADA)
        memory.act(AgentMove(call_id="call-1", tool_name="wait", arguments={}), current_turn=1)
        store.save(memory)
        writer = _Writer()

        outcome = WriteEpisodesOnLeaving(
            in_memory_being_scope(
                short_term_memories=store, episodes=InMemoryEpisodeRepository(handoff=discard_events)
            ),
            writer,
        ).execute(_command())

        assert writer.events_texts == []
        assert (outcome.experience_count, outcome.result) == (1, None)

    def test_awaited_until_turn_is_none_when_no_backstory_is_awaited(self) -> None:
        """いきさつを待っていなければ、awaited_until_turn は None になる。"""
        store = _remembered_turns(3)

        outcome = WriteEpisodesOnLeaving(
            in_memory_being_scope(
                short_term_memories=store, episodes=InMemoryEpisodeRepository(handoff=discard_events)
            ),
            _Writer(),
        ).execute(_command())

        assert outcome.awaited_until_turn is None

    def test_short_term_memory_is_not_changed(self) -> None:
        """書いても、短期記憶の出来事は外さない。"""
        store = _remembered_turns(3)
        before = store.get(ADA).experiences

        WriteEpisodesOnLeaving(
            in_memory_being_scope(
                short_term_memories=store, episodes=InMemoryEpisodeRepository(handoff=discard_events)
            ),
            _Writer(),
        ).execute(_command())

        assert store.get(ADA).experiences == before

    def test_answered_move_is_written_with_what_was_noticed(self) -> None:
        """返事の来た 1 手は「[行動] 要約」の行で、本人が知ったことはその次の観測の行で、書き手に渡る。"""
        store = InMemoryShortTermMemoryRepository(handoff=discard_events)
        memory = ShortTermMemory.empty(ADA)
        memory.act(AgentMove(call_id="call-1", tool_name="wait", arguments={}), current_turn=1)
        memory.receive_response(
            AttemptTaken(
                ActionTaken(
                    call_id="call-1", action_summary="その場で待機した", accepted=True, time=ObservedTime("1日目 朝")
                )
            ),
            current_turn=1,
        )
        memory.perceive(_observation("しばらく様子を見た。", own=True), current_turn=1)
        store.save(memory)
        writer = _Writer()

        WriteEpisodesOnLeaving(
            in_memory_being_scope(
                short_term_memories=store, episodes=InMemoryEpisodeRepository(handoff=discard_events)
            ),
            writer,
        ).execute(_command())

        assert writer.events_texts == ["- [1日目 朝] [行動] その場で待機した\n- [1日目 朝] しばらく様子を見た。"]


class TestLeavingTwice:
    """WriteEpisodesOnLeaving を 2 回呼んでも、同じ出来事のエピソードを 2 回書かないことを保証する (#2296)。"""

    def test_second_leaving_writes_only_events_after_the_first(self) -> None:
        """ターン 1〜3 を見て離れ、ターン 4〜5 を見てまた離れると、2 回目の書き手にはターン 4〜5 だけが渡り、印は 5 になる。"""
        store = _remembered_turns(3)
        writer = _Writer()
        leave = WriteEpisodesOnLeaving(
            in_memory_being_scope(
                short_term_memories=store, episodes=InMemoryEpisodeRepository(handoff=discard_events)
            ),
            writer,
        )
        leave.execute(_command())
        memory = store.get(ADA)
        for turn in (4, 5):
            memory.perceive(_observation(f"ターン {turn} の出来事"), current_turn=turn - 1)
        store.save(memory)

        second = leave.execute(_command())

        assert writer.events_texts[1].splitlines() == [f"- [1日目 朝] ターン {turn} の出来事" for turn in (4, 5)]
        assert second.written_in_episodes_until == 5

    def test_leaving_again_with_nothing_new_writes_nothing(self) -> None:
        """ターン 1〜3 を見て離れたあと、何も起きないまままた離れると、書き手は 1 回しか呼ばれない。"""
        store = _remembered_turns(3)
        writer = _Writer()
        leave = WriteEpisodesOnLeaving(
            in_memory_being_scope(
                short_term_memories=store, episodes=InMemoryEpisodeRepository(handoff=discard_events)
            ),
            writer,
        )
        leave.execute(_command())

        second = leave.execute(_command())

        assert len(writer.events_texts) == 1
        assert (second.experience_count, second.result, second.written_in_episodes_until) == (0, None, 3)


class TestMarkWhenNothingIsWritten:
    """まとめていない出来事が行にならず書き手を呼ばなかったときも、印を付けることを保証する (#2296)。"""

    def test_move_without_response_is_marked_and_not_handed_over_again(self) -> None:
        """返事の無いターン 1 の 1 手だけで離れても印は 1 になり、ターン 2 の出来事を見てまた離れると、書き手にはターン 2 だけが渡る。"""
        store = InMemoryShortTermMemoryRepository(handoff=discard_events)
        memory = ShortTermMemory.empty(ADA)
        memory.act(AgentMove(call_id="call-1", tool_name="wait", arguments={}), current_turn=1)
        store.save(memory)
        writer = _Writer()
        leave = WriteEpisodesOnLeaving(
            in_memory_being_scope(
                short_term_memories=store, episodes=InMemoryEpisodeRepository(handoff=discard_events)
            ),
            writer,
        )

        first = leave.execute(_command())
        memory = store.get(ADA)
        memory.perceive(_observation("ターン 2 の出来事"), current_turn=1)
        store.save(memory)
        second = leave.execute(_command())

        assert (first.result, first.written_in_episodes_until) == (None, 1)
        assert second.experience_count == 1
        assert writer.events_texts == ["- [1日目 朝] ターン 2 の出来事"]


class TestLeavingBeforeTheBackgroundFinishes:
    """裏の書き起こしが終わらないまま離れても、その範囲の出来事が抜け落ちず、遅れて届いても重ならないことを保証する (#2296)。"""

    def test_range_still_being_written_is_written_on_leaving_and_the_late_one_is_dropped(self) -> None:
        """ゲンのターン 1〜10 の範囲がターン 20 で埋まり、書き起こしが終わらないままターン 23 で離れると、離れるときにターン 1〜23 を書いて印は 23。遅れて届いたターン 1〜10 のエピソードは入らない。"""
        store = _remembered_turns(23)
        memory = store.get(ADA)
        memory.end_turn(turn=20)
        store.save(memory)
        writer = _Writer()
        episodes = InMemoryEpisodeRepository(handoff=discard_events)
        add = AddEpisodesToMemory(episodes, store)

        outcome = WriteEpisodesOnLeaving(
            in_memory_being_scope(short_term_memories=store, episodes=episodes), writer
        ).execute(_command())
        late = add.add(
            AddEpisodesToMemoryCommand(
                being_id=ADA,
                contents=CONTENTS,
                environment_name="廃坑の山村",
                written_turn=20,
                written_span=TurnSpan(first_turn=1, until_turn=10),
                written_in_background=True,
            )
        )

        (events_text,) = writer.events_texts
        assert events_text.splitlines() == [f"- [1日目 朝] ターン {turn} の出来事" for turn in range(1, 24)]
        assert (outcome.awaited_until_turn, outcome.written_in_episodes_until) == (10, 23)
        assert late.already_written
        assert len(episodes.list_by_being(ADA)) == 1


class _WriterWhileBackstoryLands(_Writer):
    """書いているあいだに、ターン 10 までの範囲のいきさつが短期記憶に反映される書き手。"""

    def __init__(self, store: InMemoryShortTermMemoryRepository) -> None:
        super().__init__()
        self._store = store

    def write(self, *, persona: Persona, persona_text: str, events_text: str) -> EpisodeContents:
        memory = self._store.get(ADA)
        memory.add_backstory(Backstory(flow="坑道を歩いていた", mood="", written_turn=20, until_turn=10))
        memory.clear_events()
        self._store.save(memory)
        return super().write(persona=persona, persona_text=persona_text, events_text=events_text)


class TestLeavingMarksWhatItRead:
    """離れるときの書き起こしが、書いたあとの短期記憶ではなく、読んだ材料の範囲を書いた範囲として残すことを保証する (design_decisions D2417)。"""

    def test_backstory_landing_while_writing_does_not_shrink_the_written_range(self) -> None:
        """ターン 1〜23 を材料に書いているあいだにターン 10 までのいきさつが反映されても、書いた範囲はターン 1〜23 のまま。遅れて届いたターン 1〜10 のエピソードは重なるので入らない。"""
        store = _remembered_turns(23)
        memory = store.get(ADA)
        memory.end_turn(turn=20)
        memory.clear_events()
        store.save(memory)
        episodes = InMemoryEpisodeRepository(handoff=discard_events)

        WriteEpisodesOnLeaving(
            in_memory_being_scope(short_term_memories=store, episodes=episodes), _WriterWhileBackstoryLands(store)
        ).execute(_command())
        late = AddEpisodesToMemory(episodes, store).add(
            AddEpisodesToMemoryCommand(
                being_id=ADA,
                contents=CONTENTS,
                environment_name="廃坑の山村",
                written_turn=20,
                written_span=TurnSpan(first_turn=1, until_turn=10),
                written_in_background=True,
            )
        )

        assert store.get(ADA).written_in_episodes.spans == (TurnSpan(first_turn=1, until_turn=23),)
        assert late.already_written
