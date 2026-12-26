from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence

import pytest

from ai_rpg_world.game_world.application import accept_world_time_passage
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerceptionCommand
from ai_rpg_world.game_world.application.settle_world_conditions import WorldConditionsDidNotSettleError
from ai_rpg_world.game_world.domain.perception.perception_cause import TimePassed
from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId, WorldTick
from ai_rpg_world.play_session.application.play_rounds import (
    ChoosingRefusedForPayment,
    DiscardedChoice,
    FinishedTurn,
    PlayRoundsCommand,
    PlayStopped,
    TakenTurn,
    TurnRefusedForPayment,
    WorldEnded,
)
from ai_rpg_world.play_session.domain.turn_rounds import (
    Acted,
    ChoiceFailed,
    ChoosingKeptFailing,
    RoundClosedEvent,
    RoundCount,
    RoundLimitReached,
    RoundsStoppedAs,
    TurnFinishedEvent,
    TurnOutcome,
    TurnRounds,
    Waited,
)
from tests.play_session.mine_village_session import WORLD, MineVillageSession, door_breaks_at

_HARU, _SAYO, _GEN, _MIO = PersonId("haru"), PersonId("sayo"), PersonId("gen"), PersonId("mio")
_EVERYONE = frozenset({_HARU, _SAYO, _GEN, _MIO})
_PAYMENT_REFUSAL = "LlmApiCallException: LLM API call failed: 402 Payment Required"


class _TurnTakersForTests:
    """頼まれた順に 1 人ずつターンを終える。ターンの中で世界に何かを起こしたいときは during に渡す。"""

    def __init__(
        self,
        *,
        outcomes: dict[PersonId, TurnOutcome] | None = None,
        during: Callable[[PersonId], None] = lambda person: None,
        discarded: tuple[DiscardedChoice, ...] = (),
        fails_to_let_go: bool = False,
        refusing: frozenset[PersonId] = frozenset(),
    ) -> None:
        self.fails_to_let_go = fails_to_let_go
        self._refusing = refusing
        self._outcomes = outcomes or {}
        self._during = during
        self._discarded = discarded
        self.asked: list[frozenset[PersonId]] = []
        self.finished: list[PersonId] = []

    def take_turns(self, people: Sequence[PersonId]) -> _TurnsForTests:
        self.asked.append(frozenset(people))
        self.turns = _TurnsForTests(self, tuple(people), self._discarded)
        return self.turns

    def finish(self, person: PersonId) -> TakenTurn:
        if person in self._refusing:
            return TurnRefusedForPayment(person, _PAYMENT_REFUSAL)
        self._during(person)
        self.finished.append(person)
        return FinishedTurn(person, self._outcomes.get(person, Acted()))


class _TurnsForTests:
    def __init__(
        self, takers: _TurnTakersForTests, people: tuple[PersonId, ...], discarded: tuple[DiscardedChoice, ...]
    ) -> None:
        self._takers = takers
        self._people = people
        self._discarded = discarded
        self.let_go_count = 0

    def __iter__(self) -> Iterator[TakenTurn]:
        for person in self._people:
            yield self._takers.finish(person)

    def let_go(self) -> tuple[DiscardedChoice, ...]:
        self.let_go_count += 1
        if self._takers.fails_to_let_go:
            raise OSError("executor is gone")
        return self._discarded


def _now(session: MineVillageSession) -> WorldTick:
    return session.scope.run(lambda world: world.clock().now())


def _end_world(session: MineVillageSession) -> None:
    session.scope.run(lambda world: world.ending().end(world.clock().now()))


class TestPlayRoundsStops:
    """PlayRounds が、決めた巡りの数か世界の終わりで止まり、止まった理由を返すことを保証する。"""

    def test_stops_after_the_round_limit_and_time_passes_once_per_round(self) -> None:
        """巡りの上限 3 で回すと、4 人に 3 巡りターンを頼み、世界の時刻が 3 進んで RoundLimitReached で止まる。"""
        session = MineVillageSession(round_limit=3).started()
        before = _now(session)
        takers = _TurnTakersForTests()

        stopped = session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        assert stopped == PlayStopped(RoundLimitReached())
        assert takers.asked == [_EVERYONE] * 3
        assert _now(session).value - before.value == 3

    def test_world_ending_during_a_turn_stops_before_the_next_turn(self) -> None:
        """最初にターンを終えた人の行為で世界が終わると、残りの 3 人には頼まず、時間も進めずに WorldEnded で止まる。"""
        session = MineVillageSession().started()
        before = _now(session)
        takers = _TurnTakersForTests(during=lambda person: _end_world(session))

        stopped = session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        assert stopped == PlayStopped(WorldEnded())
        assert len(takers.finished) == 1
        assert _now(session) == before

    def test_world_ending_during_a_turn_lets_the_rest_go_and_keeps_what_was_discarded(self) -> None:
        """最初の人の行為で世界が終わると、頼む先に残りを手放させ、捨てた選択を WorldEnded の止まった結果に載せる。"""
        session = MineVillageSession().started()
        mios = DiscardedChoice(person=PersonId("mio"), exchange=None, failure=None)
        takers = _TurnTakersForTests(during=lambda person: _end_world(session), discarded=(mios,))

        stopped = session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        assert stopped == PlayStopped(WorldEnded(), (mios,))
        assert takers.turns.let_go_count == 1

    def test_failure_in_a_turn_lets_the_rest_go_before_it_propagates(self) -> None:
        """ターンの最中に世界の側の例外が出ると、頼む先に残りを手放させてから、その例外をそのまま上に出す。"""
        session = MineVillageSession().started()

        def broken(person: PersonId) -> None:
            raise RuntimeError("world store is broken")

        takers = _TurnTakersForTests(during=broken)

        with pytest.raises(RuntimeError, match="world store is broken"):
            session.play_rounds(takers)(PlayRoundsCommand(WORLD))
        assert takers.turns.let_go_count == 1

    def test_failure_while_letting_go_does_not_replace_the_original_error(self) -> None:
        """ターンの最中の例外のあと、残りを手放すときにも例外が出たら、上に出るのはターンの最中の例外のほう。"""
        session = MineVillageSession().started()

        def broken(person: PersonId) -> None:
            raise RuntimeError("world store is broken")

        takers = _TurnTakersForTests(during=broken, fails_to_let_go=True)

        with pytest.raises(RuntimeError, match="world store is broken"):
            session.play_rounds(takers)(PlayRoundsCommand(WORLD))

    def test_world_already_ended_asks_nobody(self) -> None:
        """始める前に世界が終わっていれば、誰にもターンを頼まずに WorldEnded で止まる。"""
        session = MineVillageSession().started()
        _end_world(session)
        takers = _TurnTakersForTests()

        stopped = session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        assert stopped == PlayStopped(WorldEnded())
        assert takers.asked == []

    def test_choosing_that_keeps_failing_stops_the_play(self) -> None:
        """4 人とも LLM の呼び出しに失敗し続けると、8 件目のある 2 巡り目を閉じて時間を進めてから、8 件の理由を持つ ChoosingKeptFailing で止まる。"""
        session = MineVillageSession().started()
        before = _now(session)
        failed = ChoiceFailed("Timeout: no reply")
        takers = _TurnTakersForTests(outcomes={person: failed for person in _EVERYONE})

        stopped = session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        assert stopped == PlayStopped(ChoosingKeptFailing(("Timeout: no reply",) * 8))
        assert len(takers.finished) == 8
        assert _now(session).value - before.value == 2

    def test_play_given_up_on_choosing_asks_nobody_when_called_again(self) -> None:
        """選ぶことを諦めて止まった遊びをもう一度回すと、誰にも頼まずに ChoosingKeptFailing で止まる。"""
        session = MineVillageSession().started()
        failed = ChoiceFailed("Timeout: no reply")
        session.play_rounds(_TurnTakersForTests(outcomes={person: failed for person in _EVERYONE}))(
            PlayRoundsCommand(WORLD)
        )
        again = _TurnTakersForTests()

        stopped = session.play_rounds(again)(PlayRoundsCommand(WORLD))

        assert isinstance(stopped.reason, ChoosingKeptFailing)
        assert again.asked == []

    def test_people_left_in_the_round_take_their_turns_after_choosing_kept_failing(self) -> None:
        """3 巡り目の 1 人目で失敗が 8 件続いても、その巡りの残りの 3 人にターンを終えさせ、巡りを閉じてから ChoosingKeptFailing で止まる。"""
        session = MineVillageSession().started()
        failed = ChoiceFailed("Timeout: no reply")

        class FailsFromTheSecondToTheNinthTurn(_TurnTakersForTests):
            def finish(self, person: PersonId) -> FinishedTurn:
                self.finished.append(person)
                return FinishedTurn(person, failed if 2 <= len(self.finished) <= 9 else Acted())

        takers = FailsFromTheSecondToTheNinthTurn()

        stopped = session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        assert stopped == PlayStopped(ChoosingKeptFailing(("Timeout: no reply",) * 8))
        assert len(takers.finished) == 12
        assert session.turn_rounds.get(WORLD).memento().open_round is None


def _interrupt_and_resume(session: MineVillageSession) -> None:
    def interrupt_and_resume(rounds: TurnRounds) -> None:
        rounds.stop(RoundsStoppedAs.INTERRUPTED)
        rounds.resume(RoundCount(3))

    rounds = session.turn_rounds.get(WORLD)
    interrupt_and_resume(rounds)
    session.turn_rounds.save(rounds)


class TestPlayRoundsStopsOnPaymentRefusal:
    """PlayRounds が、支払いを理由に断られた人の手番を巡りに残し、時間を進めずに止まり、続きでその手番から回すことを保証する (D2761)。"""

    def test_refused_turn_stops_the_play_without_closing_the_round(self) -> None:
        """1 巡り目でゲンが断られると、ほかの 3 人は手を打ち、巡りを閉じず時間も進めずに、理由を持つ ChoosingRefusedForPayment で止まる。"""
        session = MineVillageSession().started()
        before = _now(session)
        takers = _TurnTakersForTests(refusing=frozenset({_GEN}))

        stopped = session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        assert stopped == PlayStopped(ChoosingRefusedForPayment((_PAYMENT_REFUSAL,)))
        assert set(takers.finished) == {_HARU, _SAYO, _MIO}
        assert _now(session) == before
        assert session.turn_rounds.get(WORLD).due_turns() == (_GEN,)

    def test_resumed_play_starts_with_the_refused_turn(self) -> None:
        """止まった遊びを続けると、最初にゲンだけに手番を頼み、巡りを閉じて時間を 1 進め、そのあとは 4 人に頼む。"""
        session = MineVillageSession(round_limit=2).started()
        before = _now(session)
        session.play_rounds(_TurnTakersForTests(refusing=frozenset({_GEN})))(PlayRoundsCommand(WORLD))
        _interrupt_and_resume(session)
        takers = _TurnTakersForTests()

        stopped = session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        assert takers.asked[:2] == [frozenset({_GEN}), _EVERYONE]
        assert stopped == PlayStopped(RoundLimitReached())
        assert _now(session).value - before.value == 3

    def test_refused_again_after_resuming_stops_at_once_each_time(self) -> None:
        """続けてもまたゲンが断られると、そのたびにゲンだけに頼んで時間を進めずに止まり、3 回繰り返しても手番を終えた記録は増えない。"""
        session = MineVillageSession().started()
        session.play_rounds(_TurnTakersForTests(refusing=frozenset({_GEN})))(PlayRoundsCommand(WORLD))
        before = _now(session)
        open_round_before = session.turn_rounds.get(WORLD).memento().open_round

        results = []
        for _ in range(3):
            _interrupt_and_resume(session)
            takers = _TurnTakersForTests(refusing=frozenset({_GEN}))
            results.append((session.play_rounds(takers)(PlayRoundsCommand(WORLD)), takers.asked))

        assert results == [(PlayStopped(ChoosingRefusedForPayment((_PAYMENT_REFUSAL,))), [frozenset({_GEN})])] * 3
        assert _now(session) == before
        assert session.turn_rounds.get(WORLD).memento().open_round == open_round_before

    def test_transient_failure_in_the_same_round_is_still_counted(self) -> None:
        """同じ巡りでハル・サヨ・ミオが一時的な失敗、ゲンが支払いの断りを受けると、失敗の連続にはハル・サヨ・ミオの 3 件だけが数えられる。"""
        session = MineVillageSession().started()
        failed = ChoiceFailed("Timeout: no reply")
        takers = _TurnTakersForTests(
            outcomes={person: failed for person in (_HARU, _SAYO, _MIO)}, refusing=frozenset({_GEN})
        )

        session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        assert session.turn_rounds.get(WORLD).memento().failure_streak.reasons == ("Timeout: no reply",) * 3


class TestPlayRoundsTurns:
    """PlayRounds が、巡りの決まり (TurnRounds) に従ってターンを頼み、終えた順と巡りの閉じを記録に渡すことを保証する。"""

    def test_person_who_waited_is_not_asked_next_round(self) -> None:
        """巡り 1 でゲンが待つを選ぶと、巡り 2 ではゲンを除く 3 人にだけ頼む。"""
        session = MineVillageSession(round_limit=2).started()
        takers = _TurnTakersForTests(outcomes={_GEN: Waited()})

        session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        assert takers.asked == [_EVERYONE, _EVERYONE - {_GEN}]

    def test_notable_observation_wakes_the_waiting_person_next_round(self) -> None:
        """巡り 2 のあいだに、待っているゲンのいる南の横坑口で扉が壊れると、巡り 3 でゲンにまた頼む。"""
        session = MineVillageSession(round_limit=3, wake_waiting_after=10).started()

        def door_breaks_in_round_two(person: PersonId) -> None:
            if len(takers.asked) == 2 and person == _HARU:
                session.deliver_perception(
                    DeliverPerceptionCommand(cause=TimePassed(), stimuli=(door_breaks_at(SpotId("south_adit_mouth")),))
                )

        takers = _TurnTakersForTests(outcomes={_GEN: Waited()}, during=door_breaks_in_round_two)

        session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        assert [_GEN in asked for asked in takers.asked] == [True, False, True]

    def test_turns_and_round_closings_reach_the_record_in_order(self) -> None:
        """1 巡り回すと、4 人の TurnFinishedEvent が順番 1〜4 で出たあとに、巡り 1 の RoundClosedEvent が出る。"""
        session = MineVillageSession(round_limit=1).started()
        takers = _TurnTakersForTests()

        session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        events = [e for e in session.turn_round_events if isinstance(e, (TurnFinishedEvent, RoundClosedEvent))]
        assert [(type(e), getattr(e, "order", None)) for e in events] == [
            (TurnFinishedEvent, 1),
            (TurnFinishedEvent, 2),
            (TurnFinishedEvent, 3),
            (TurnFinishedEvent, 4),
            (RoundClosedEvent, None),
        ]
        assert [e.person for e in events if isinstance(e, TurnFinishedEvent)] == takers.finished


class TestRoundClosedWithTheWorldTime:
    """PlayRounds が、巡りを閉じることを、世界の時間を進めて落ち着かせることと同じ確定に乗せることを保証する (#2346)。"""

    def test_failure_while_settling_leaves_the_round_open_and_the_clock_where_it_was(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """1 巡り目の全員がターンを終えたあと、落ち着かせるところで例外が出ると、時刻も閉じた巡りの数も変わらず、巡りは全員が終えたまま開いている。"""
        session = MineVillageSession(round_limit=3).started()
        before = _now(session)

        def fail(*_: object) -> None:
            raise WorldConditionsDidNotSettleError("settling kept firing")

        monkeypatch.setattr(accept_world_time_passage, "settle_in", fail)

        with pytest.raises(WorldConditionsDidNotSettleError):
            session.play_rounds(_TurnTakersForTests())(PlayRoundsCommand(WORLD))

        rounds = session.turn_rounds.get(WORLD).memento()
        assert _now(session) == before
        assert rounds.closed_rounds == 0
        assert rounds.open_round is not None and set(rounds.open_round.finished) == _EVERYONE
