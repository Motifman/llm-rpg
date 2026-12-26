from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest

from ai_rpg_world.being.contract import UNKNOWN, Observation, ObservedTime, SeenOrHeard, UnknownValue
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId
from ai_rpg_world.game_world.domain.value_object.readiness_to_act import (
    FreeToAct,
    InTheMiddleOfAction,
    ReadinessToAct,
    TravellingBetweenSpots,
    UnableToAct,
)
from ai_rpg_world.play_session.domain.failures_by_person import FailuresByPerson
from ai_rpg_world.play_session.domain.observations_held_while_choosing import ObservationsHeldWhileChoosing
from ai_rpg_world.play_session.domain.open_round import OpenRound
from ai_rpg_world.play_session.domain.play_session_exception import (
    RoundAlreadyOpenException,
    RoundLeftOpenException,
    RoundNotOpenException,
    RoundsStillRunningException,
    RoundsStoppedException,
    RoundStillHasTurnsException,
    RoundValidationException,
    TurnNotDueException,
)
from ai_rpg_world.play_session.domain.turn_rounds import (
    Acted,
    ChoiceFailed,
    ChoosingKeptFailing,
    ChoseNoAction,
    ObservationPassedOnEvent,
    RoundClosedEvent,
    RoundCount,
    RoundLimitReached,
    RoundOpenedEvent,
    RoundsStoppedAs,
    SkippedTurn,
    TurnFinishedEvent,
    TurnOutcome,
    TurnRounds,
    TurnSkipReason,
    Waited,
)
from ai_rpg_world.play_session.domain.waiting_people import WaitingPeople, WaitingSince
from tests.play_session.play_state_examples import CALL_TO_MIO, turn_rounds_in_the_middle_of_round_two

_WORLD = WorldId("mine_village_v2#1")
_HARU, _SAYO, _GEN, _MIO = PersonId("haru"), PersonId("sayo"), PersonId("gen"), PersonId("mio")
_ALL_FREE: dict[PersonId, ReadinessToAct] = {p: FreeToAct() for p in (_HARU, _SAYO, _GEN, _MIO)}


def _rounds(*, round_limit: int = 100, wake_waiting_after: int = 3) -> TurnRounds:
    return TurnRounds(_WORLD, round_limit=RoundCount(round_limit), wake_waiting_after=RoundCount(wake_waiting_after))


def _play_round(rounds: TurnRounds, readiness: dict[PersonId, ReadinessToAct], **outcomes: TurnOutcome) -> None:
    rounds.open_round(readiness)
    for person in rounds.due_turns():
        rounds.finish_turn(person, outcomes.get(person.value, Acted()))
    rounds.close_round()


class TestWhoGetsATurn:
    """TurnRounds.open_round が、世界の答えた動ける度合いと、待つ・呼びかけから、その巡りでターンを回す人を決めることを保証する。"""

    def test_everyone_free_to_act_gets_a_turn(self) -> None:
        """4 人とも何もしていなければ、4 人ともターンが回る。"""
        rounds = _rounds()

        rounds.open_round(_ALL_FREE)

        assert rounds.due_turns() == (_HARU, _SAYO, _GEN, _MIO)

    def test_only_mio_gets_a_turn_in_the_d2225_scene(self) -> None:
        """ハルは移動中、サヨは気を失っていて、ゲンは前の巡りで待つを選んだとき、ターンはミオにだけ回る (D2225 の場面)。"""
        rounds = _rounds()
        _play_round(rounds, _ALL_FREE, gen=Waited())

        rounds.open_round({_HARU: TravellingBetweenSpots(), _SAYO: UnableToAct(), _GEN: FreeToAct(), _MIO: FreeToAct()})

        assert rounds.due_turns() == (_MIO,)

    def test_person_in_the_middle_of_action_gets_a_turn_when_addressed(self) -> None:
        """探している最中 (InTheMiddleOfAction) のハルも、前の巡りで自分に向けた観測 (addressed_to_self=True) を受けていれば、ターンが回る。"""
        rounds = _rounds()
        rounds.notice_observation(_HARU, _observation(wants_wake=True, addressed_to_self=True))

        rounds.open_round({_HARU: InTheMiddleOfAction()})

        assert rounds.due_turns() == (_HARU,)

    def test_person_in_the_middle_of_action_is_not_woken_by_what_only_calls_attention(self) -> None:
        """探している最中のハルは、目立つだけで自分に向けたものではない観測 (wants_wake=True、addressed_to_self=False) では、ターンが回らない。"""
        rounds = _rounds()
        rounds.notice_observation(_HARU, _observation(wants_wake=True, addressed_to_self=False))

        rounds.open_round({_HARU: InTheMiddleOfAction()})

        assert rounds.due_turns() == ()

    def test_being_addressed_is_used_up_by_the_turn(self) -> None:
        """自分に向けた観測で回ったターンを終えたら、次の巡りでは、探している最中のハルにはもう回らない。"""
        rounds = _rounds()
        rounds.notice_observation(_HARU, _observation(wants_wake=True, addressed_to_self=True))
        _play_round(rounds, {_HARU: InTheMiddleOfAction()})

        rounds.open_round({_HARU: InTheMiddleOfAction()})

        assert rounds.due_turns() == ()

    def test_being_addressed_while_unable_is_not_carried_over(self) -> None:
        """気を失っているあいだに受けた自分に向けた観測は、その後に行為の最中になった巡りへ持ち越されない。"""
        rounds = _rounds()
        rounds.notice_observation(_SAYO, _observation(wants_wake=True, addressed_to_self=True))
        _play_round(rounds, {_SAYO: UnableToAct()})

        rounds.open_round({_SAYO: InTheMiddleOfAction()})

        assert rounds.due_turns() == ()

    def test_travelling_person_gets_no_turn_even_when_addressed(self) -> None:
        """通路の上を移動している (TravellingBetweenSpots) ハルには、前の巡りで自分に向けた観測を受けていても、ターンは回らない。"""
        rounds = _rounds()
        rounds.notice_observation(_HARU, _observation(wants_wake=True, addressed_to_self=True))

        rounds.open_round({_HARU: TravellingBetweenSpots()})

        assert rounds.due_turns() == ()

    def test_travelling_person_is_skipped_with_its_own_reason(self) -> None:
        """自分に向けた観測を受けて移動しているハルを飛ばすと、RoundOpenedEvent に、行為の最中とは別の「移動の途中」の理由が残る。"""
        rounds = _rounds()
        rounds.notice_observation(_HARU, _observation(wants_wake=True, addressed_to_self=True))

        rounds.open_round({_HARU: TravellingBetweenSpots()})

        [opened] = [e for e in rounds.get_events() if isinstance(e, RoundOpenedEvent)]
        assert opened.skipped == (SkippedTurn(_HARU, TurnSkipReason.TRAVELLING_BETWEEN_SPOTS),)

    def test_being_addressed_while_travelling_is_not_carried_past_arrival(self) -> None:
        """移動の途中に受けた自分に向けた観測は、着いたあとに行為の最中になった巡りへ持ち越されない。"""
        rounds = _rounds()
        rounds.notice_observation(_HARU, _observation(wants_wake=True, addressed_to_self=True))
        _play_round(rounds, {_HARU: TravellingBetweenSpots()})

        rounds.open_round({_HARU: InTheMiddleOfAction()})

        assert rounds.due_turns() == ()

    def test_unable_person_gets_no_turn_even_when_addressed(self) -> None:
        """気を失っているサヨには、自分に向けた観測を受けてもターンは回らない。"""
        rounds = _rounds()
        rounds.notice_observation(_SAYO, _observation(wants_wake=True, addressed_to_self=True))

        rounds.open_round({_SAYO: UnableToAct()})

        assert rounds.due_turns() == ()

    def test_round_opened_event_tells_who_was_skipped_and_why(self) -> None:
        """D2225 の場面で巡りを開くと、RoundOpenedEvent に、ハルは行為の最中で自分に向けたものが無い、サヨは動けない、ゲンは待っている、と飛ばした理由が人ごとに残る。"""
        rounds = _rounds()
        _play_round(rounds, _ALL_FREE, gen=Waited())
        rounds.notice_observation(_HARU, _observation(wants_wake=True, addressed_to_self=False))

        rounds.open_round({_HARU: InTheMiddleOfAction(), _SAYO: UnableToAct(), _GEN: FreeToAct(), _MIO: FreeToAct()})

        [opened] = [e for e in rounds.get_events() if isinstance(e, RoundOpenedEvent)][-1:]
        assert opened.due == (_MIO,)
        assert opened.skipped == (
            SkippedTurn(_HARU, TurnSkipReason.IN_THE_MIDDLE_OF_ACTION_AND_NOT_ADDRESSED),
            SkippedTurn(_SAYO, TurnSkipReason.UNABLE_TO_ACT),
            SkippedTurn(_GEN, TurnSkipReason.WAITING),
        )


class TestWaiting:
    """待つを選んだ人が、呼びかけか、決めた巡りの数が経つまでターンを受けないことを保証する。"""

    def test_waiting_person_is_skipped_for_the_set_number_of_rounds(self) -> None:
        """起こすまでの長さが 3 のとき、巡り 1 で待つを選んだゲンは、巡り 2〜4 は飛ばされ、巡り 5 でターンが戻る。"""
        rounds = _rounds(wake_waiting_after=3)
        _play_round(rounds, {_GEN: FreeToAct()}, gen=Waited())
        skipped = []
        for _ in range(3):
            rounds.open_round({_GEN: FreeToAct()})
            skipped.append(rounds.due_turns())
            rounds.close_round()

        rounds.open_round({_GEN: FreeToAct()})

        assert skipped == [(), (), ()]
        assert rounds.due_turns() == (_GEN,)

    def test_call_wakes_waiting_person_on_the_next_round(self) -> None:
        """待っているゲンが呼びかけを受けると、次の巡りでターンが回る。"""
        rounds = _rounds(wake_waiting_after=3)
        _play_round(rounds, {_GEN: FreeToAct()}, gen=Waited())
        rounds.notice_observation(_GEN, _observation(wants_wake=True))

        rounds.open_round({_GEN: FreeToAct()})

        assert rounds.due_turns() == (_GEN,)

    def test_acting_after_being_woken_ends_the_wait(self) -> None:
        """起こされたゲンが待つ以外を選ぶと、次の巡りからは毎回ターンが回る。"""
        rounds = _rounds(wake_waiting_after=3)
        _play_round(rounds, {_GEN: FreeToAct()}, gen=Waited())
        rounds.notice_observation(_GEN, _observation(wants_wake=True))
        _play_round(rounds, {_GEN: FreeToAct()})

        rounds.open_round({_GEN: FreeToAct()})

        assert rounds.due_turns() == (_GEN,)


def _observation(
    wants_wake: bool | None, addressed_to_self: bool | UnknownValue = UNKNOWN, *, body: str = "扉が壊れた"
) -> Observation:
    return Observation(
        body=body,
        route=SeenOrHeard(),
        time=ObservedTime(display="tick 1"),
        subject_is_self=False,
        subject_name=UNKNOWN,
        source=UNKNOWN,
        place=UNKNOWN,
        addressed_to_self=addressed_to_self,
        wants_wake=wants_wake,
    )


class TestNoticeObservation:
    """TurnRounds.notice_observation が、wants_wake の立った観測だけを呼びかけとして数えることを保証する。"""

    def test_observation_that_wants_wake_wakes_the_waiting_person(self) -> None:
        """待っているゲンに wants_wake=True の観測が届くと、次の巡りでターンが回る。"""
        rounds = _rounds(wake_waiting_after=3)
        _play_round(rounds, {_GEN: FreeToAct()}, gen=Waited())

        rounds.notice_observation(_GEN, _observation(True))
        rounds.open_round({_GEN: FreeToAct()})

        assert rounds.due_turns() == (_GEN,)

    @pytest.mark.parametrize("wants_wake", [False, None], ids=["not_to_wake", "no_advice"])
    def test_observation_without_wants_wake_does_not_wake(self, wants_wake: bool | None) -> None:
        """待っているゲンに wants_wake が False か None の観測が届いても、次の巡りでターンは回らない。"""
        rounds = _rounds(wake_waiting_after=3)
        _play_round(rounds, {_GEN: FreeToAct()}, gen=Waited())

        rounds.notice_observation(_GEN, _observation(wants_wake))
        rounds.open_round({_GEN: FreeToAct()})

        assert rounds.due_turns() == ()


def _passed_on(rounds: TurnRounds) -> list[tuple[PersonId, str]]:
    return [(e.person, e.observation.body) for e in rounds.get_events() if isinstance(e, ObservationPassedOnEvent)]


class TestObservationsWhileChoosing:
    """TurnRounds が、まだ選んでいる人に届いた観測を預かり、その人のターンを終えたあとで本人に回し、呼びかけを数えることを保証する。"""

    def test_observation_to_someone_not_choosing_is_passed_on_at_once(self) -> None:
        """選んでいないゲンに届いた観測は、その場で本人に回る。"""
        rounds = _rounds()
        rounds.open_round({_GEN: FreeToAct()})

        rounds.notice_observation(_GEN, _observation(False))

        assert _passed_on(rounds) == [(_GEN, "扉が壊れた")]

    def test_observation_to_someone_choosing_is_held_until_the_turn_ends(self) -> None:
        """ミオとゲンが選んでいるあいだにゲンへ届いた観測は、ゲンのターンを終えるまで回らず、終えたあとに 1 回だけ回る。"""
        rounds = _rounds()
        rounds.open_round({_MIO: FreeToAct(), _GEN: FreeToAct()})
        rounds.begin_choosing((_MIO, _GEN))
        rounds.finish_choosing(_MIO)
        rounds.finish_turn(_MIO, Acted())

        rounds.notice_observation(_GEN, _observation(False))
        held = _passed_on(rounds)
        rounds.finish_choosing(_GEN)
        rounds.finish_turn(_GEN, Acted())

        assert held == []
        assert _passed_on(rounds) == [(_GEN, "扉が壊れた")]

    def test_held_observation_comes_after_the_turn_is_finished(self) -> None:
        """預かった観測は、そのターンを終えた記録 (TurnFinishedEvent) より後に回る。"""
        rounds = _rounds()
        rounds.open_round({_GEN: FreeToAct()})
        rounds.begin_choosing((_GEN,))
        rounds.notice_observation(_GEN, _observation(False))

        rounds.finish_turn(_GEN, Acted())

        kinds = [type(e) for e in rounds.get_events()][-2:]
        assert kinds == [TurnFinishedEvent, ObservationPassedOnEvent]

    def test_held_observation_is_not_passed_on_again_in_a_later_turn(self) -> None:
        """巡り 1 で預かってターンの終わりに回した観測は、巡り 2 でゲンがまた選んでターンを終えても、もう一度は回らない。"""
        rounds = _rounds()
        rounds.open_round({_GEN: FreeToAct()})
        rounds.begin_choosing((_GEN,))
        rounds.notice_observation(_GEN, _observation(False))
        rounds.finish_turn(_GEN, Acted())
        rounds.close_round()
        rounds.open_round({_GEN: FreeToAct()})
        rounds.begin_choosing((_GEN,))

        rounds.finish_turn(_GEN, Acted())

        assert _passed_on(rounds) == [(_GEN, "扉が壊れた")]

    def test_observation_after_the_choice_came_back_is_passed_on_at_once(self) -> None:
        """選び終えて行為を確定させているあいだのゲンに届いた観測 (自分の行為の結果など) は、預からずに回る。"""
        rounds = _rounds()
        rounds.open_round({_GEN: FreeToAct()})
        rounds.begin_choosing((_GEN,))
        rounds.finish_choosing(_GEN)

        rounds.notice_observation(_GEN, _observation(False))

        assert _passed_on(rounds) == [(_GEN, "扉が壊れた")]

    def test_people_still_choosing_receive_what_was_held_when_they_are_stopped(self) -> None:
        """3 人が選んでいるうちにゲンだけが手を打ち、残りの人に考えるのをやめさせると、ミオとサヨに預かった観測が、届いた順に 1 回ずつ回る。"""
        rounds = _rounds()
        rounds.open_round({_MIO: FreeToAct(), _GEN: FreeToAct(), _SAYO: FreeToAct()})
        rounds.begin_choosing((_MIO, _GEN, _SAYO))
        rounds.finish_choosing(_GEN)
        rounds.notice_observation(_MIO, _observation(False, body="籠が上がった"))
        rounds.notice_observation(_SAYO, _observation(False, body="籠が上がった"))
        rounds.notice_observation(_MIO, _observation(False, body="籠は戻らなかった"))
        rounds.finish_turn(_GEN, Acted())
        before = _passed_on(rounds)

        rounds.let_everyone_stop_choosing()
        rounds.let_everyone_stop_choosing()

        assert before == []
        assert [text for person, text in _passed_on(rounds) if person == _MIO] == ["籠が上がった", "籠は戻らなかった"]
        assert [text for person, text in _passed_on(rounds) if person == _SAYO] == ["籠が上がった"]
        assert rounds.memento().held == ObservationsHeldWhileChoosing()

    def test_people_who_stopped_choosing_have_not_taken_their_turns(self) -> None:
        """考えるのをやめさせても、その人のターンを終えたことにはならず、あとから届いた観測は預からずに回る。"""
        rounds = _rounds()
        rounds.open_round({_MIO: FreeToAct()})
        rounds.begin_choosing((_MIO,))

        rounds.let_everyone_stop_choosing()
        rounds.notice_observation(_MIO, _observation(False))

        assert rounds.due_turns() == (_MIO,)
        assert not [e for e in rounds.get_events() if isinstance(e, TurnFinishedEvent)]
        assert _passed_on(rounds) == [(_MIO, "扉が壊れた")]

    def test_nobody_receives_anything_when_stopped_after_the_round_is_closed(self) -> None:
        """全員がターンを終えて巡りを閉じたあとに考えるのをやめさせても、渡し終えた観測はもう一度回らない。"""
        rounds = _rounds()
        rounds.open_round({_GEN: FreeToAct()})
        rounds.begin_choosing((_GEN,))
        rounds.notice_observation(_GEN, _observation(False))
        rounds.finish_turn(_GEN, Acted())
        rounds.close_round()

        rounds.let_everyone_stop_choosing()

        assert _passed_on(rounds) == [(_GEN, "扉が壊れた")]

    def test_call_held_while_choosing_wakes_the_person_who_chose_to_wait(self) -> None:
        """選んでいるあいだに目立つ知らせを預かったゲンが待つを選んでも、次の巡りでターンが回る。"""
        rounds = _rounds(wake_waiting_after=3)
        rounds.open_round({_GEN: FreeToAct()})
        rounds.begin_choosing((_GEN,))
        rounds.notice_observation(_GEN, _observation(True))
        rounds.finish_turn(_GEN, Waited())
        rounds.close_round()

        rounds.open_round({_GEN: FreeToAct()})

        assert rounds.due_turns() == (_GEN,)

    def test_call_held_while_choosing_brings_a_turn_back_in_the_middle_of_action(self) -> None:
        """選んでいるあいだに自分に向けた観測を預かったハルが移動を始めても、次の巡りでターンが回る。"""
        rounds = _rounds()
        rounds.open_round({_HARU: FreeToAct()})
        rounds.begin_choosing((_HARU,))
        rounds.notice_observation(_HARU, _observation(True, addressed_to_self=True))
        rounds.finish_turn(_HARU, Acted())
        rounds.close_round()

        rounds.open_round({_HARU: InTheMiddleOfAction()})

        assert rounds.due_turns() == (_HARU,)

    def test_choosing_someone_without_a_turn_is_refused(self) -> None:
        """その巡りにターンの無いサヨを、選んでいる人にはできない。"""
        rounds = _rounds()
        rounds.open_round({_GEN: FreeToAct(), _SAYO: UnableToAct()})

        with pytest.raises(TurnNotDueException):
            rounds.begin_choosing((_SAYO,))

    def test_nothing_is_held_once_the_round_is_closed(self) -> None:
        """全員が選んでいるあいだに観測が届いても、巡りを閉じたときには預かりが残らず、全部回り終えている。"""
        rounds = _rounds()
        rounds.open_round({_MIO: FreeToAct(), _GEN: FreeToAct()})
        rounds.begin_choosing((_MIO, _GEN))
        rounds.notice_observation(_MIO, _observation(False))
        rounds.notice_observation(_GEN, _observation(False))
        rounds.finish_turn(_GEN, Acted())
        rounds.finish_turn(_MIO, Acted())

        rounds.close_round()

        assert sorted(p.value for p, _ in _passed_on(rounds)) == ["gen", "mio"]


class TestTurnsWithinARound:
    """1 つの巡りの中で、ターンを終えた順が記録され、全員が終えるまで巡りを閉じられないことを保証する。"""

    def test_finished_turn_leaves_the_due_turns(self) -> None:
        """ミオがターンを終えると、残りのターンからミオが消える。"""
        rounds = _rounds()
        rounds.open_round(_ALL_FREE)

        rounds.finish_turn(_MIO, Acted())

        assert rounds.due_turns() == (_HARU, _SAYO, _GEN)

    def test_order_of_finishing_is_recorded(self) -> None:
        """ミオ・ゲンの順に返事が返って終えると、TurnFinishedEvent の order は 1・2 になる。"""
        rounds = _rounds()
        rounds.open_round({_GEN: FreeToAct(), _MIO: FreeToAct()})

        rounds.finish_turn(_MIO, Acted())
        rounds.finish_turn(_GEN, Waited())

        finished = [e for e in rounds.get_events() if isinstance(e, TurnFinishedEvent)]
        assert [(e.person, e.order, e.outcome) for e in finished] == [(_MIO, 1, Acted()), (_GEN, 2, Waited())]

    def test_finishing_a_turn_not_due_is_refused(self) -> None:
        """ターンの無いサヨがターンを終えようとすると TurnNotDueException を投げる。"""
        rounds = _rounds()
        rounds.open_round({_SAYO: UnableToAct(), _MIO: FreeToAct()})

        with pytest.raises(TurnNotDueException):
            rounds.finish_turn(_SAYO, Acted())

    def test_finishing_the_same_turn_twice_is_refused(self) -> None:
        """同じ巡りでミオが 2 度ターンを終えようとすると TurnNotDueException を投げる。"""
        rounds = _rounds()
        rounds.open_round({_MIO: FreeToAct()})
        rounds.finish_turn(_MIO, Acted())

        with pytest.raises(TurnNotDueException):
            rounds.finish_turn(_MIO, Acted())

    def test_round_with_turns_left_cannot_be_closed(self) -> None:
        """ゲンのターンが残っているうちに巡りを閉じようとすると RoundStillHasTurnsException を投げ、巡りは開いたまま。"""
        rounds = _rounds()
        rounds.open_round({_GEN: FreeToAct(), _MIO: FreeToAct()})
        rounds.finish_turn(_MIO, Acted())

        with pytest.raises(RoundStillHasTurnsException):
            rounds.close_round()
        assert rounds.due_turns() == (_GEN,)

    def test_round_cannot_be_opened_twice(self) -> None:
        """開いている巡りをもう一度開こうとすると RoundAlreadyOpenException を投げる。"""
        rounds = _rounds()
        rounds.open_round(_ALL_FREE)

        with pytest.raises(RoundAlreadyOpenException):
            rounds.open_round(_ALL_FREE)

    def test_due_turns_before_opening_is_refused(self) -> None:
        """巡りを開く前に残りのターンを問うと RoundNotOpenException を投げる。"""
        with pytest.raises(RoundNotOpenException):
            _rounds().due_turns()

    def test_round_with_no_turns_can_be_closed_at_once(self) -> None:
        """誰にもターンが無い巡りは、開いてすぐ閉じられる (時間だけが進む)。"""
        rounds = _rounds()
        rounds.open_round({_SAYO: UnableToAct()})

        rounds.close_round()

        assert [type(e) for e in rounds.get_events()] == [RoundOpenedEvent, RoundClosedEvent]


class TestRoundLimit:
    """決めた巡りの数を閉じ終えると、TurnRounds が上限に届いたと答えることを保証する。"""

    def test_reaches_the_limit_after_closing_that_many_rounds(self) -> None:
        """上限 2 のとき、1 巡り閉じた時点では届かず、2 巡り閉じると届く。"""
        rounds = _rounds(round_limit=2)
        _play_round(rounds, _ALL_FREE)
        after_one = rounds.reason_to_stop()

        _play_round(rounds, _ALL_FREE)

        assert after_one is None
        assert rounds.reason_to_stop() == RoundLimitReached()

    def test_closed_rounds_are_numbered_from_one(self) -> None:
        """2 巡り閉じると、RoundClosedEvent の巡りの番号は 1・2 になる。"""
        rounds = _rounds()
        _play_round(rounds, _ALL_FREE)
        _play_round(rounds, _ALL_FREE)

        assert [e.round for e in rounds.get_events() if isinstance(e, RoundClosedEvent)] == [1, 2]

    @pytest.mark.parametrize("value", [0, -1, True])
    def test_round_count_must_be_a_positive_int(self, value: int) -> None:
        """巡りの数に 0 以下や真偽値を渡すと RoundValidationException を投げる。"""
        with pytest.raises(RoundValidationException):
            RoundCount(value)


_FAILED = ChoiceFailed("Timeout: no reply in 95 seconds")


class TestChoiceFailures:
    """選べなかったターン (ChoiceFailed) が、同じ人の 3 回続きで待つ扱いになり、全員の 8 件続きが 2 巡りにまたがると選ぶことを諦めることを保証する。"""

    def test_three_failures_in_a_row_make_the_person_wait(self) -> None:
        """ミオが巡り 1〜3 と続けて選べないと、巡り 4 ではミオにターンが回らない。"""
        rounds = _rounds(wake_waiting_after=3)
        for _ in range(3):
            _play_round(rounds, {_MIO: FreeToAct()}, mio=_FAILED)

        rounds.open_round({_MIO: FreeToAct()})

        assert rounds.due_turns() == ()

    def test_a_choice_in_between_starts_the_count_over(self) -> None:
        """ミオが 2 回続けて選べず、次に選べたあと、また 2 回選べなくても、ミオにはターンが回る。"""
        rounds = _rounds(wake_waiting_after=3)
        for outcome in (_FAILED, _FAILED, Acted(), _FAILED, _FAILED):
            _play_round(rounds, {_MIO: FreeToAct()}, mio=outcome)

        rounds.open_round({_MIO: FreeToAct()})

        assert rounds.due_turns() == (_MIO,)

    def test_failures_after_waiting_are_counted_from_one(self) -> None:
        """3 回続けて選べずに待たされたミオは、戻ってから 1 回選べなくても、次の巡りでまたターンが回る (数え直して 1 回目)。"""
        rounds = _rounds(wake_waiting_after=1)
        for outcome in (_FAILED, _FAILED, _FAILED, None, _FAILED):
            if outcome is None:
                rounds.open_round({_MIO: FreeToAct()})
                rounds.close_round()
                continue
            _play_round(rounds, {_MIO: FreeToAct()}, mio=outcome)

        rounds.open_round({_MIO: FreeToAct()})

        assert rounds.due_turns() == (_MIO,)

    def test_gives_up_after_eight_failures_across_two_rounds(self) -> None:
        """4 人とも 2 巡り続けて選べないと (8 件、2 巡り)、選ぶことを諦める。7 件の時点ではまだ諦めない。"""
        rounds = _rounds()
        _play_round(rounds, _ALL_FREE, haru=_FAILED, sayo=_FAILED, gen=_FAILED, mio=_FAILED)
        rounds.open_round(_ALL_FREE)
        for person in (_HARU, _SAYO, _GEN):
            rounds.finish_turn(person, _FAILED)
        after_seven = rounds.reason_to_stop()

        rounds.finish_turn(_MIO, _FAILED)

        assert after_seven is None
        assert isinstance(rounds.reason_to_stop(), ChoosingKeptFailing)

    def test_eight_failures_within_one_round_do_not_give_up(self) -> None:
        """8 人が同じ巡りで全員選べなくても、1 巡りに収まっているので諦めない。provider が一瞬遅れただけのことがあるため。"""
        rounds = _rounds()
        eight = {PersonId(f"p{i}"): FreeToAct() for i in range(8)}
        rounds.open_round(eight)

        for person in eight:
            rounds.finish_turn(person, _FAILED)

        assert rounds.reason_to_stop() is None

    def test_a_choice_breaks_the_streak_of_failures(self) -> None:
        """7 件続けて選べなかったあとに 1 人が選べると、続きが切れ、そのあと 2 巡りにまたがって 2 件選べなくても諦めない。"""
        rounds = _rounds()
        _play_round(rounds, _ALL_FREE, haru=_FAILED, sayo=_FAILED, gen=_FAILED, mio=_FAILED)
        rounds.open_round(_ALL_FREE)
        for person in (_HARU, _SAYO, _GEN):
            rounds.finish_turn(person, _FAILED)
        rounds.finish_turn(_MIO, Acted())
        rounds.close_round()

        _play_round(rounds, {_MIO: FreeToAct()}, mio=_FAILED)
        _play_round(rounds, {_MIO: FreeToAct()}, mio=_FAILED)

        assert rounds.reason_to_stop() is None

    def test_a_choice_forgets_the_rounds_of_earlier_failures(self) -> None:
        """2 巡りにまたがる 7 件のあとに選べたターンが入ると、そのあと 1 つの巡りで 8 人が選べなくても、巡りが 1 つなので諦めない。"""
        rounds = _rounds()
        _play_round(rounds, _ALL_FREE, haru=_FAILED, sayo=_FAILED, gen=_FAILED, mio=_FAILED)
        rounds.open_round(_ALL_FREE)
        for person in (_HARU, _SAYO, _GEN):
            rounds.finish_turn(person, _FAILED)
        rounds.finish_turn(_MIO, Acted())
        rounds.close_round()
        eight = {PersonId(f"p{i}"): FreeToAct() for i in range(8)}
        rounds.open_round(eight)

        for person in eight:
            rounds.finish_turn(person, _FAILED)

        assert rounds.reason_to_stop() is None

    def test_giving_up_keeps_the_reasons_of_the_failures(self) -> None:
        """8 件続けて選べずに諦めると、その 8 件の理由を起きた順に残し、そのあとにまた選べなくても理由は変わらない。"""
        rounds = _rounds()
        rounds.open_round(_ALL_FREE)
        for person in _ALL_FREE:
            rounds.finish_turn(person, ChoiceFailed(f"Timeout: {person.value}"))
        rounds.close_round()
        rounds.open_round(_ALL_FREE)

        for person in _ALL_FREE:
            rounds.finish_turn(person, ChoiceFailed(f"RateLimit: {person.value}"))
        rounds.close_round()
        rounds.open_round({_HARU: FreeToAct()})
        rounds.finish_turn(_HARU, ChoiceFailed("Timeout: once more"))

        assert rounds.reason_to_stop() == ChoosingKeptFailing(
            (
                *(f"Timeout: {p.value}" for p in _ALL_FREE),
                *(f"RateLimit: {p.value}" for p in _ALL_FREE),
            )
        )

    def test_giving_up_is_kept_even_if_a_choice_comes_later(self) -> None:
        """一度諦めたら、そのあとに選べたターンが届いても諦めたままでいる。"""
        rounds = _rounds()
        _play_round(rounds, _ALL_FREE, haru=_FAILED, sayo=_FAILED, gen=_FAILED, mio=_FAILED)
        _play_round(rounds, _ALL_FREE, haru=_FAILED, sayo=_FAILED, gen=_FAILED, mio=_FAILED)
        rounds.open_round({_HARU: FreeToAct()})

        rounds.finish_turn(_HARU, Acted())

        assert isinstance(rounds.reason_to_stop(), ChoosingKeptFailing)


class TestTurnsWithoutAnAction:
    """世界に渡す行動を選ばなかったターン (ChoseNoAction) が、失敗の続きを切り、待つ扱いにもしないことを保証する。"""

    def test_turn_without_an_action_starts_the_count_of_that_person_over(self) -> None:
        """ミオが 2 回続けて選べず、次に思い出すだけのターンを終え、また 1 回選べなくても、次の巡りでミオにターンが回る。"""
        rounds = _rounds(wake_waiting_after=3)
        for outcome in (_FAILED, _FAILED, ChoseNoAction(), _FAILED):
            _play_round(rounds, {_MIO: FreeToAct()}, mio=outcome)

        rounds.open_round({_MIO: FreeToAct()})

        assert rounds.due_turns() == (_MIO,)

    def test_turn_without_an_action_breaks_the_streak_of_failures(self) -> None:
        """7 件続けて選べなかったあとに思い出すだけのターンが入ると、続きが切れ、そのあと 2 巡りにまたがって 2 件選べなくても止めない。"""
        rounds = _rounds()
        _play_round(rounds, _ALL_FREE, haru=_FAILED, sayo=_FAILED, gen=_FAILED, mio=_FAILED)
        rounds.open_round(_ALL_FREE)
        for person in (_HARU, _SAYO, _GEN):
            rounds.finish_turn(person, _FAILED)
        rounds.finish_turn(_MIO, ChoseNoAction())
        rounds.close_round()

        _play_round(rounds, {_MIO: FreeToAct()}, mio=_FAILED)
        _play_round(rounds, {_MIO: FreeToAct()}, mio=_FAILED)

        assert rounds.reason_to_stop() is None

    def test_turn_without_an_action_is_not_waiting(self) -> None:
        """思い出すだけのターンを終えたゲンには、次の巡りでもターンが回る。"""
        rounds = _rounds()
        _play_round(rounds, {_GEN: FreeToAct()}, gen=ChoseNoAction())

        rounds.open_round({_GEN: FreeToAct()})

        assert rounds.due_turns() == (_GEN,)


class TestWaitingAfterChoicesKeptFailing:
    """3 回続けて選べずに待ちに入った人を、自分から待った人と見分けられる理由で飛ばし、同じ規則で起こすことを保証する。"""

    def test_person_waiting_after_failures_is_skipped_for_a_reason_of_its_own(self) -> None:
        """ミオが 3 回続けて選べず、ゲンが待つを選んだあとの巡りでは、ミオは WAITING_AFTER_CHOICES_KEPT_FAILING、ゲンは WAITING で飛ばされる。"""
        rounds = _rounds()
        _play_round(rounds, {_MIO: FreeToAct()}, mio=_FAILED)
        _play_round(rounds, {_MIO: FreeToAct()}, mio=_FAILED)
        _play_round(rounds, {_MIO: FreeToAct(), _GEN: FreeToAct()}, mio=_FAILED, gen=Waited())

        rounds.open_round({_MIO: FreeToAct(), _GEN: FreeToAct()})

        [opened] = [e for e in rounds.get_events() if isinstance(e, RoundOpenedEvent)][-1:]
        assert opened.skipped == (
            SkippedTurn(_MIO, TurnSkipReason.WAITING_AFTER_CHOICES_KEPT_FAILING),
            SkippedTurn(_GEN, TurnSkipReason.WAITING),
        )

    def test_person_waiting_after_failures_is_woken_by_a_call(self) -> None:
        """3 回続けて選べずに待っているミオも、目立つ知らせ (wants_wake=True) を受けると、次の巡りでターンが戻る。"""
        rounds = _rounds(wake_waiting_after=10)
        for _ in range(3):
            _play_round(rounds, {_MIO: FreeToAct()}, mio=_FAILED)
        rounds.notice_observation(_MIO, _observation(wants_wake=True, addressed_to_self=False))

        rounds.open_round({_MIO: FreeToAct()})

        assert rounds.due_turns() == (_MIO,)

    def test_choosing_to_wait_after_failures_is_plain_waiting(self) -> None:
        """2 回続けて選べなかったゲンが次に待つを選ぶと、次の巡りでは WAITING で飛ばされる。"""
        rounds = _rounds()
        _play_round(rounds, {_GEN: FreeToAct()}, gen=_FAILED)
        _play_round(rounds, {_GEN: FreeToAct()}, gen=_FAILED)
        _play_round(rounds, {_GEN: FreeToAct()}, gen=Waited())

        rounds.open_round({_GEN: FreeToAct()})

        [opened] = [e for e in rounds.get_events() if isinstance(e, RoundOpenedEvent)][-1:]
        assert opened.skipped == (SkippedTurn(_GEN, TurnSkipReason.WAITING),)


class TestReasonToStop:
    """TurnRounds.reason_to_stop が、巡りの上限と選び続けた失敗のどちらで止めるかを決めることを保証する。"""

    def test_there_is_no_reason_to_stop_before_any_round(self) -> None:
        """巡りを 1 つも回していないときは、止める理由は無い。"""
        assert _rounds().reason_to_stop() is None

    def test_choosing_kept_failing_wins_over_the_round_limit(self) -> None:
        """上限 2 で、4 人とも 2 巡り続けて選べずに上限まで閉じると、止める理由は RoundLimitReached ではなく ChoosingKeptFailing になる。
        上限で覆うと、壊れた run が正常に終わったように記録されるため。"""
        rounds = _rounds(round_limit=2)
        _play_round(rounds, _ALL_FREE, haru=_FAILED, sayo=_FAILED, gen=_FAILED, mio=_FAILED)
        _play_round(rounds, _ALL_FREE, haru=_FAILED, sayo=_FAILED, gen=_FAILED, mio=_FAILED)

        assert rounds.reason_to_stop() == ChoosingKeptFailing((_FAILED.reason,) * 8)


class TestTurnRoundsMemento:
    """TurnRounds の memento が、巡りの途中の状態を作り直し、作り直した巡りが元と同じに進むことを保証する (#2346)。"""

    def test_restored_rounds_keep_the_same_memento_and_emit_no_events(self) -> None:
        """2 巡り目の途中の巡りを memento から作り直すと、memento が元と同じで、作り直しではイベントを出さない。"""
        rounds = turn_rounds_in_the_middle_of_round_two()

        restored = TurnRounds.from_memento(rounds.memento())

        assert restored.memento() == rounds.memento()
        assert restored.get_events() == []

    def test_restored_rounds_hand_the_held_call_to_mio_after_her_turn(self) -> None:
        """作り直した巡りでも、残りはハルとミオで、ミオがターンを終えると預かっていた呼びかけがミオに渡る。"""
        restored = TurnRounds.from_memento(turn_rounds_in_the_middle_of_round_two().memento())

        assert restored.due_turns() == (_HARU, _MIO)
        restored.finish_turn(_MIO, Acted())

        passed = [e for e in restored.get_events() if isinstance(e, ObservationPassedOnEvent)]
        assert [(e.person, e.observation) for e in passed] == [(_MIO, CALL_TO_MIO)]

    def test_restored_rounds_keep_sayo_waiting_and_count_gens_failures(self) -> None:
        """作り直した巡りでも、待っているサヨは 3 巡り目に飛ばされ、ゲンはあと 1 回選べないと待つ人になる。"""
        restored = TurnRounds.from_memento(turn_rounds_in_the_middle_of_round_two().memento())
        restored.finish_turn(_HARU, Acted())
        restored.finish_turn(_MIO, Acted())
        restored.close_round()

        restored.open_round({p: FreeToAct() for p in (_HARU, _SAYO, _GEN, _MIO)})
        restored.finish_turn(_GEN, ChoiceFailed("ValueError: unknown tool"))
        restored.finish_turn(_HARU, Acted())
        restored.finish_turn(_MIO, Acted())
        restored.close_round()
        restored.open_round({p: FreeToAct() for p in (_HARU, _SAYO, _GEN, _MIO)})

        assert restored.due_turns() == (_HARU, _MIO)

    def test_negative_closed_rounds_are_refused(self) -> None:
        """閉じた巡りの数が負の memento からは作らず、RoundValidationException で断る。"""
        memento = replace(turn_rounds_in_the_middle_of_round_two().memento(), closed_rounds=-1, open_round=None)

        with pytest.raises(RoundValidationException):
            TurnRounds.from_memento(memento)

    def test_open_round_that_does_not_follow_the_closed_rounds_is_refused(self) -> None:
        """閉じた巡りが 1 つなのに、開いている巡りの番号が 3 の memento は、RoundValidationException で断る。"""
        memento = turn_rounds_in_the_middle_of_round_two().memento()
        assert memento.open_round is not None
        memento = replace(memento, open_round=replace(memento.open_round, number=3))

        with pytest.raises(RoundValidationException):
            TurnRounds.from_memento(memento)

    @pytest.mark.parametrize(
        "change",
        [
            lambda opened: replace(opened, finished=(_SAYO,)),
            lambda opened: replace(opened, finished=(_GEN, _GEN)),
        ],
        ids=["finished_by_someone_not_due", "finished_twice"],
    )
    def test_open_round_with_inconsistent_turns_is_refused(self, change: Callable[[OpenRound], OpenRound]) -> None:
        """回っていないサヨが終えたことになっている、またはゲンが 2 回終えたことになっている巡りは、RoundValidationException で断る。"""
        memento = turn_rounds_in_the_middle_of_round_two().memento()
        assert memento.open_round is not None

        with pytest.raises(RoundValidationException):
            TurnRounds.from_memento(replace(memento, open_round=change(memento.open_round)))

    def test_failure_count_below_one_is_refused(self) -> None:
        """ゲンの選べなかった数が 0 と書かれた memento は、RoundValidationException で断る。"""
        memento = turn_rounds_in_the_middle_of_round_two().memento()

        with pytest.raises(RoundValidationException):
            TurnRounds.from_memento(replace(memento, failures_by_person=FailuresByPerson({_GEN: 0})))

    def test_waiting_that_starts_after_the_current_round_is_refused(self) -> None:
        """今は 2 巡り目なのに、サヨが 5 巡り目から待っている memento は、RoundValidationException で断る。"""
        memento = turn_rounds_in_the_middle_of_round_two().memento()
        waiting = WaitingPeople({_SAYO: WaitingSince(5, TurnSkipReason.WAITING)})

        with pytest.raises(RoundValidationException):
            TurnRounds.from_memento(replace(memento, waiting=waiting))


def _three_rounds_played(round_limit: int = 3) -> TurnRounds:
    rounds = _rounds(round_limit=round_limit)
    for _ in range(3):
        _play_round(rounds, _ALL_FREE)
    return rounds


def _given_up() -> TurnRounds:
    """4 人とも 2 巡り続けて選べず、巡りの切れ目で中断したところ。"""
    rounds = _rounds()
    for _ in range(2):
        _play_round(rounds, _ALL_FREE, haru=_FAILED, sayo=_FAILED, gen=_FAILED, mio=_FAILED)
    rounds.stop(RoundsStoppedAs.INTERRUPTED)
    return rounds


class TestStoppingAndResumingRounds:
    """TurnRounds の stop と resume が、止めた巡りだけを続けさせ、終わりで止めた開いたままの巡りは続けさせないことを保証する (#2346、D2761)。"""

    def test_interrupted_rounds_open_no_more_rounds(self) -> None:
        """3 巡り閉じたあとで中断すると、止め方が中断になり、次の巡りを開こうとすると RoundsStoppedException で断る。"""
        rounds = _three_rounds_played()

        rounds.stop(RoundsStoppedAs.INTERRUPTED)

        assert rounds.stopped_as is RoundsStoppedAs.INTERRUPTED
        with pytest.raises(RoundsStoppedException):
            rounds.open_round(_ALL_FREE)

    def test_rounds_can_be_interrupted_in_the_middle_of_a_round(self) -> None:
        """巡りを開いたままでも中断でき、開いていた巡りと、残りの手番はそのまま残る (D2761)。"""
        rounds = _rounds()
        rounds.open_round(_ALL_FREE)
        rounds.finish_turn(_HARU, Acted())

        rounds.stop(RoundsStoppedAs.INTERRUPTED)

        assert rounds.stopped_as is RoundsStoppedAs.INTERRUPTED
        assert rounds.due_turns() == (_SAYO, _GEN, _MIO)

    def test_rounds_can_end_in_the_middle_of_a_round(self) -> None:
        """巡りの途中 (世界が終わった、など) でも、終わりとして止められる。"""
        rounds = _rounds()
        rounds.open_round(_ALL_FREE)

        rounds.stop(RoundsStoppedAs.ENDED)

        assert rounds.stopped_as is RoundsStoppedAs.ENDED

    def test_rounds_cannot_be_stopped_twice(self) -> None:
        """中断した巡りをもう一度止めようとすると、RoundsStoppedException で断る。"""
        rounds = _three_rounds_played()
        rounds.stop(RoundsStoppedAs.INTERRUPTED)

        with pytest.raises(RoundsStoppedException):
            rounds.stop(RoundsStoppedAs.ENDED)

    def test_running_rounds_cannot_resume(self) -> None:
        """止めていない巡りを続けようとすると、RoundsStillRunningException で断る。巡りの途中で落ちた run を開き直さないため。"""
        rounds = _three_rounds_played()

        with pytest.raises(RoundsStillRunningException):
            rounds.resume(RoundCount(3))

    def test_rounds_ended_in_the_middle_of_a_round_cannot_resume(self) -> None:
        """巡りの途中で終わった巡りを続けようとすると、RoundLeftOpenException で断る。"""
        rounds = _rounds()
        rounds.open_round(_ALL_FREE)
        rounds.stop(RoundsStoppedAs.ENDED)

        with pytest.raises(RoundLeftOpenException):
            rounds.resume(RoundCount(3))

    @pytest.mark.parametrize("how", [RoundsStoppedAs.INTERRUPTED, RoundsStoppedAs.ENDED])
    def test_resumed_rounds_play_the_given_number_of_rounds_more(self, how: RoundsStoppedAs) -> None:
        """上限 3 で 3 巡り閉じて止めたあと、3 巡り延ばして続けると、上限で止まる理由が消え、さらに 3 巡り閉じると上限で止まる。"""
        rounds = _three_rounds_played(round_limit=3)
        assert rounds.reason_to_stop() == RoundLimitReached()
        rounds.stop(how)

        rounds.resume(RoundCount(3))

        assert (rounds.stopped_as, rounds.reason_to_stop()) == (None, None)
        for _ in range(2):
            _play_round(rounds, _ALL_FREE)
        assert rounds.reason_to_stop() is None
        _play_round(rounds, _ALL_FREE)
        assert rounds.reason_to_stop() == RoundLimitReached()

    def test_rounds_resumed_after_giving_up_count_failures_from_the_start(self) -> None:
        """4 人とも 2 巡り選べずに諦めて止めた巡りを続けると、止める理由が消え、7 件の失敗では諦めず、2 巡りにまたがる 8 件でまた諦める。"""
        rounds = _given_up()

        rounds.resume(RoundCount(10))

        after_resuming = rounds.reason_to_stop()
        rounds.open_round(_ALL_FREE)
        for person in _ALL_FREE:
            rounds.finish_turn(person, _FAILED)
        rounds.close_round()
        rounds.open_round(_ALL_FREE)
        for person in (_HARU, _SAYO, _GEN):
            rounds.finish_turn(person, _FAILED)
        after_seven = rounds.reason_to_stop()
        rounds.finish_turn(_MIO, _FAILED)
        assert (after_resuming, after_seven) == (None, None)
        assert rounds.reason_to_stop() == ChoosingKeptFailing((_FAILED.reason,) * 8)

    def test_rounds_resumed_after_giving_up_let_everyone_who_only_failed_act(self) -> None:
        """諦めるまでに 3 回選べず待ちに入っていたハルとゲンも、続けた最初の巡りでターンが回る。自分で待つと決めたサヨは待ったままでいる。"""
        rounds = _rounds(wake_waiting_after=10)
        three = {p: FreeToAct() for p in (_SAYO, _HARU, _GEN)}
        _play_round(rounds, three, haru=_FAILED, gen=_FAILED, sayo=Waited())
        for _ in range(2):
            _play_round(rounds, three, haru=_FAILED, gen=_FAILED)
        for _ in range(2):
            _play_round(rounds, {_MIO: FreeToAct()}, mio=_FAILED)
        assert isinstance(rounds.reason_to_stop(), ChoosingKeptFailing)
        rounds.stop(RoundsStoppedAs.INTERRUPTED)

        rounds.resume(RoundCount(10))
        rounds.open_round(_ALL_FREE)

        assert set(rounds.due_turns()) == {_HARU, _GEN, _MIO}

    def test_rounds_resumed_after_giving_up_count_each_persons_failures_from_the_start(self) -> None:
        """2 回ずつ選べずに諦めて止めた巡りを続けて、ミオがまた 1 回選べなくても、待ちに入らず次の巡りでターンが回る。"""
        rounds = _given_up()
        rounds.resume(RoundCount(10))

        _play_round(rounds, {_MIO: FreeToAct()}, mio=_FAILED)
        rounds.open_round({_MIO: FreeToAct()})

        assert rounds.due_turns() == (_MIO,)

    def test_rounds_resumed_from_the_limit_keep_counting_failures(self) -> None:
        """失敗が 4 件続いたところで上限に届いて止めた巡りを続けると、数えは残り、あと 4 件で諦める。通しで回したときと同じにするため。"""
        rounds = _rounds(round_limit=1)
        _play_round(rounds, _ALL_FREE, haru=_FAILED, sayo=_FAILED, gen=_FAILED, mio=_FAILED)
        rounds.stop(RoundsStoppedAs.INTERRUPTED)

        rounds.resume(RoundCount(10))
        _play_round(rounds, _ALL_FREE, haru=_FAILED, sayo=_FAILED, gen=_FAILED, mio=_FAILED)

        assert isinstance(rounds.reason_to_stop(), ChoosingKeptFailing)

    def test_stopped_rounds_keep_how_they_stopped_through_the_memento(self) -> None:
        """中断した巡りを memento から作り直すと、止め方が中断のまま残る。"""
        rounds = _three_rounds_played()
        rounds.stop(RoundsStoppedAs.INTERRUPTED)

        restored = TurnRounds.from_memento(rounds.memento())

        assert restored.stopped_as is RoundsStoppedAs.INTERRUPTED

    def test_memento_interrupted_with_an_open_round_keeps_the_round_open(self) -> None:
        """開いている巡りがある中断の memento から作り直すと、巡りは開いたまま、残りの手番も同じに残る (D2761)。"""
        memento = replace(turn_rounds_in_the_middle_of_round_two().memento(), stopped_as=RoundsStoppedAs.INTERRUPTED)

        restored = TurnRounds.from_memento(memento)

        assert restored.memento() == memento
        assert restored.due_turns() == turn_rounds_in_the_middle_of_round_two().due_turns()


def _interrupted_with_gen_left_due() -> TurnRounds:
    """1 巡り目でハル・サヨ・ミオが手を打ち、ゲンの手番だけを残して中断した巡り。"""
    rounds = _rounds(round_limit=10)
    rounds.open_round(_ALL_FREE)
    rounds.begin_choosing(rounds.due_turns())
    for person in (_HARU, _SAYO, _MIO):
        rounds.finish_choosing(person)
        rounds.finish_turn(person, Acted())
    rounds.finish_choosing(_GEN)
    rounds.leave_turn_due(_GEN)
    rounds.stop(RoundsStoppedAs.INTERRUPTED)
    rounds.clear_events()
    return rounds


class TestTurnsLeftDue:
    """TurnRounds.leave_turn_due と take_up_round が、断られた人の手番だけを巡りに残し、続きでその手番から巡りを続けることを保証する (D2761)。"""

    def test_turn_left_due_stays_in_the_round(self) -> None:
        """ゲンの手番を残すと、巡りにはゲンの手番だけが残り、巡りは閉じられない。"""
        rounds = _interrupted_with_gen_left_due()

        assert rounds.due_turns() == (_GEN,)

    def test_leaving_a_turn_due_is_not_counted_as_a_failure(self) -> None:
        """手番を残すのは選べなかったことにならないので、TurnFinishedEvent を出さず、失敗の連続にも人ごとの失敗にも数えない。"""
        rounds = _rounds()
        for _ in range(3):
            rounds.open_round({_GEN: FreeToAct()})
            rounds.begin_choosing((_GEN,))
            rounds.finish_choosing(_GEN)
            rounds.leave_turn_due(_GEN)
            rounds.stop(RoundsStoppedAs.INTERRUPTED)
            rounds.resume(RoundCount(10))
            rounds.take_up_round({_GEN: FreeToAct()})
            rounds.finish_turn(_GEN, Acted())
            rounds.close_round()

        rounds.open_round({_GEN: FreeToAct()})

        assert rounds.due_turns() == (_GEN,)
        assert rounds.memento().failure_streak.reasons == ()
        assert not any(
            isinstance(e, TurnFinishedEvent) and isinstance(e.outcome, ChoiceFailed) for e in rounds.get_events()
        )

    def test_observation_held_for_the_person_left_due_is_passed_on_before_later_ones(self) -> None:
        """ゲンが考えているあいだに届いた観測は、手番を残した時点で回り、そのあとに届いた観測より前に並ぶ。"""
        rounds = _rounds()
        rounds.open_round({_GEN: FreeToAct(), _MIO: FreeToAct()})
        rounds.begin_choosing((_GEN, _MIO))
        rounds.notice_observation(_GEN, _observation(False, body="考えているあいだの音"))
        rounds.finish_choosing(_GEN)

        rounds.leave_turn_due(_GEN)
        rounds.notice_observation(_GEN, _observation(False, body="あとの音"))

        assert _passed_on(rounds) == [(_GEN, "考えているあいだの音"), (_GEN, "あとの音")]

    def test_turn_cannot_be_left_due_twice(self) -> None:
        """手番を終えたハルの手番を残そうとすると TurnNotDueException で断る。"""
        rounds = _rounds()
        rounds.open_round(_ALL_FREE)
        rounds.finish_turn(_HARU, Acted())

        with pytest.raises(TurnNotDueException):
            rounds.leave_turn_due(_HARU)

    def test_resumed_round_is_taken_up_without_opening_a_new_one(self) -> None:
        """中断した巡りを続けて take_up_round を呼ぶと、新しい巡りを開かず (RoundOpenedEvent を出さず)、ゲンの手番だけが回る。"""
        rounds = _interrupted_with_gen_left_due()
        rounds.resume(RoundCount(3))

        rounds.take_up_round(_ALL_FREE)

        assert rounds.due_turns() == (_GEN,)
        assert not any(isinstance(e, RoundOpenedEvent) for e in rounds.get_events())

    def test_people_who_acted_before_stopping_get_no_second_turn_in_the_round(self) -> None:
        """続きの巡りでゲンが手を打つと巡りを閉じられ、ハル・サヨ・ミオはその巡りで 2 回目の手番をもらわない。閉じた巡りは 1 つになる。"""
        rounds = _interrupted_with_gen_left_due()
        rounds.resume(RoundCount(3))
        rounds.take_up_round(_ALL_FREE)

        rounds.finish_turn(_GEN, Acted())
        rounds.close_round()

        assert rounds.memento().closed_rounds == 1
        finished = [e.person for e in rounds.get_events() if isinstance(e, TurnFinishedEvent)]
        assert finished == [_GEN]

    def test_resumed_round_counts_as_the_first_of_the_more_rounds(self) -> None:
        """中断した巡りを 1 巡り延ばして続けると、残りの手番を回して巡りを閉じたところで上限で止まる。"""
        rounds = _interrupted_with_gen_left_due()
        rounds.resume(RoundCount(1))
        rounds.take_up_round(_ALL_FREE)

        rounds.finish_turn(_GEN, Acted())
        rounds.close_round()

        assert rounds.reason_to_stop() == RoundLimitReached()

    def test_take_up_round_opens_a_new_round_when_none_is_open(self) -> None:
        """開いている巡りが無いときの take_up_round は、open_round と同じく新しい巡りを開く。"""
        rounds = _rounds()

        rounds.take_up_round(_ALL_FREE)

        assert rounds.due_turns() == (_HARU, _SAYO, _GEN, _MIO)
        assert any(isinstance(e, RoundOpenedEvent) for e in rounds.get_events())

    def test_stopped_round_is_not_taken_up(self) -> None:
        """中断したまま続けていない巡りに take_up_round を呼ぶと、RoundsStoppedException で断る。"""
        rounds = _interrupted_with_gen_left_due()

        with pytest.raises(RoundsStoppedException):
            rounds.take_up_round(_ALL_FREE)
