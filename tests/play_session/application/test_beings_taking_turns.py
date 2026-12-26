from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

import pytest

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCallFailed,
    ActionChoosingCompletion,
    ActionChoosingRefusedForPayment,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.being.application.recent_events_text import recent_events_text
from ai_rpg_world.being.contract import Observation, OwnAction
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode import Episode, EpisodeIndex
from ai_rpg_world.being.domain.short_term_memory import Attempt, AttemptTaken, Perception
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerceptionCommand
from ai_rpg_world.game_world.application.world_has_ended import WorldHasEnded, WorldHasEndedCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.trigger import WorldConditionsSettling
from ai_rpg_world.game_world.domain.exception.world_consistency_exception import WorldInconsistentException
from ai_rpg_world.game_world.domain.perception.oneself import Oneself
from ai_rpg_world.game_world.domain.perception.perception_cause import TimePassed
from ai_rpg_world.game_world.domain.value_object import (
    Count,
    FlagId,
    ItemSpecId,
    ObjectId,
    PassageId,
    PersonId,
    SpotId,
    SpotSectionId,
    StateKeyId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.value_object.readiness_to_act import FreeToAct
from ai_rpg_world.game_world.domain.whereabouts import AtSpot, OpenArea, PersonBody
from ai_rpg_world.play_session.application.beings_taking_turns import BeingsTakingTurnsAtOnce
from ai_rpg_world.play_session.application.play_rounds import (
    ChoosingRefusedForPayment,
    DiscardedChoice,
    PlayRoundsCommand,
    PlayStopped,
    WorldEnded,
)
from ai_rpg_world.play_session.domain.turn_rounds import (
    ChoiceFailed,
    ChoseNoAction,
    ObservationPassedOnEvent,
    RoundCount,
    RoundLimitReached,
    RoundOpenedEvent,
    RoundsStoppedAs,
    SkippedTurn,
    TurnFinishedEvent,
    TurnSkipReason,
)
from tests.play_session.mine_village_session import WORLD, MineVillageSession, door_breaks_at, mine_village_design
from tests.support.scripted_action_choosing import ScriptedActionChoosing

_GEN = PersonId("gen")
_HARU = PersonId("haru")


def _reply(tool_name: str, call_id: str, **arguments: object) -> ActionChoosingReply:
    return ActionChoosingReply(tool_call=ToolCallReply(tool_name=tool_name, arguments=arguments, call_id=call_id))


def _murmur(call_id: str) -> ActionChoosingReply:
    return _reply("speak", call_id, reach="ふつうの声で話す", content="ふむ")


def _murmuring(count: int) -> list[ActionChoosingReply]:
    return [_murmur(f"murmur_{i}") for i in range(count)]


def _turn_order(session: MineVillageSession) -> tuple[PersonId, ...]:
    return session.casts.get(WORLD).people()


def _answered_attempts(session: MineVillageSession, person: PersonId) -> list[Attempt]:
    return [
        e
        for e in session.short_term_memories.get(BeingId(person.value)).unsummarized()
        if isinstance(e, Attempt) and e.is_answered()
    ]


def _accepted(attempt: Attempt) -> bool:
    assert isinstance(attempt.response, AttemptTaken)
    return attempt.response.taken.accepted


def _noticed_right_after(session: MineVillageSession, person: PersonId, attempt: Attempt) -> Observation:
    experiences = session.short_term_memories.get(BeingId(person.value)).unsummarized()
    noticed = experiences[experiences.index(attempt) + 1]
    assert isinstance(noticed, Perception) and isinstance(noticed.observation.route, OwnAction)
    return noticed.observation


class _AnswersByPerson(ActionChoosingCompletion):
    """1 人ずつ頼まれるので、巡りの残りのターンの先頭を、いま頼まれている人とみなして答えを選ぶ。決めていない人はふつうの声で一言つぶやく。"""

    def __init__(self, session: MineVillageSession, answers: dict[PersonId, list[ActionChoosingReply]]) -> None:
        self._session = session
        self._answers = answers
        self.asked: list[PersonId] = []
        self.prompts: list[tuple[PersonId, str]] = []
        self.systems: list[tuple[PersonId, str]] = []

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        person = self._session.turn_rounds.get(WORLD).due_turns()[0]
        self.asked.append(person)
        self.prompts.append((person, messages[-1]["content"]))
        self.systems.append((person, messages[0]["content"]))
        planned = self._answers.get(person, [])
        return planned.pop(0) if planned else _murmur(f"murmur_{len(self.asked)}")


class _FailingFor(_AnswersByPerson):
    """決めた人の呼び出しだけを、決めた例外 (既定は LLM の呼び出しの時間切れ) で落とす。"""

    def __init__(
        self,
        session: MineVillageSession,
        failing: PersonId,
        error: Exception = ActionChoosingCallFailed("LlmApiCallException: no reply in 95 seconds"),
    ) -> None:
        super().__init__(session, {})
        self._failing = failing
        self._error = error

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        reply = super().choose_action(messages, tools, reasoning_off=reasoning_off)
        if self.asked[-1] == self._failing:
            raise self._error
        return reply


def _ready_to_start_the_lift(session: WorldSession) -> None:
    facts, world = session.facts(), session.aggregates()
    nouns, now = facts.nouns(), facts.now()
    for flag in nouns.all_flags():
        if flag.flag_id in (FlagId("generator_running"), FlagId("generator_warm")):
            world.flags().raise_flag(flag, WorldConditionsSettling(now))
    [fuel] = [k for k in nouns.object_of(ObjectId("generator")).state_keys if k.key == StateKeyId("fuel")]
    world.object_state(ObjectId("generator")).add_to_count(fuel, Count(2))
    key = world.bring_item_into_world(nouns.item_spec_of(ItemSpecId("lift_key")), now)
    world.inventory(_GEN).receive(key, ItemSpecId("lift_key"), WorldTick(0))
    world.whereabouts().teleport(PersonBody(_GEN), nouns.spot_of(SpotId("lift_landing")), now)
    world.whereabouts().enter_section(PersonBody(_GEN), nouns.section_of(SpotSectionId("cage")), frozenset())


class _DoorBreaksWhileGenChooses(_AnswersByPerson):
    """ゲンに頼まれているあいだに、ゲンのいる南の横坑口で扉が壊れたことを世界から届ける。"""

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        if self._session.turn_rounds.get(WORLD).due_turns()[0] == _GEN:
            self._session.deliver_perception(
                DeliverPerceptionCommand(cause=TimePassed(), stimuli=(door_breaks_at(SpotId("south_adit_mouth")),))
            )
        return super().choose_action(messages, tools, reasoning_off=reasoning_off)


class _DoorBreaksAndGenFails(_DoorBreaksWhileGenChooses):
    """扉が壊れたことを届けたあと、ゲンの呼び出しだけを LLM の時間切れのように落とす。"""

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        reply = super().choose_action(messages, tools, reasoning_off=reasoning_off)
        if self.asked[-1] == _GEN:
            raise ActionChoosingCallFailed("LlmApiCallException: no reply in 95 seconds")
        return reply


class TestChoosingOneByOne:
    """BeingsTakingTurnsOneByOne が、巡りの頭で全員に場面を渡してから 1 人ずつ選ばせ、まだ選び終えていない人に届いた観測をその人のターンの後に回すことを保証する。"""

    def test_what_gen_perceived_while_choosing_comes_after_his_own_result(self) -> None:
        """1 人ずつ回すとき、ゲンが選んでいるあいだに南の横坑口で扉が壊れると、ゲンの短期記憶には自分の試みのあとに「扉が壊れた」が並ぶ。"""
        session = MineVillageSession(round_limit=1).started()
        answers = _DoorBreaksWhileGenChooses(session, {})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        gens = session.short_term_memories.get(BeingId(_GEN.value)).unsummarized()
        kinds = [
            "own" if isinstance(e, Attempt) else e.observation.body
            for e in gens
            if isinstance(e, Attempt) or (isinstance(e, Perception) and "扉" in e.observation.body)
        ]
        assert kinds == ["own", "扉が壊れた"]

    def test_what_gen_perceives_from_his_own_action_reaches_him_before_his_turn_ends(self) -> None:
        """1 人ずつ回すとき、ゲンがカンテラを灯すと、自分の行為で届いた「カンテラの灯を手に入れた。」は預からず、ゲンのターンを終えるより前に渡る。"""
        session = MineVillageSession(round_limit=1, delivers_world_events=True).started()
        session.scope.run(_ready_to_start_the_lift)
        answers = _AnswersByPerson(
            session, {_GEN: [_reply("interact", "light", target="カンテラ", how="油を足して灯す")]}
        )

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        gens = [
            "finished" if isinstance(e, TurnFinishedEvent) else e.observation.body.template
            for e in session.turn_round_events
            if getattr(e, "person", None) == _GEN and isinstance(e, (TurnFinishedEvent, ObservationPassedOnEvent))
        ]
        assert gens.index("カンテラの灯を手に入れた。") < gens.index("finished")

    def test_what_gen_perceived_while_his_call_failed_reaches_him_after_the_failed_turn(self) -> None:
        """1 人ずつ回すとき、ゲンが選んでいるあいだに扉が壊れ、そのあとゲンの呼び出しが落ちても、「扉が壊れた」は失敗したターンを終えたあとにゲンへ渡る。"""
        session = MineVillageSession(round_limit=1).started()
        answers = _DoorBreaksAndGenFails(session, {})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        gens = [
            "finished" if isinstance(e, TurnFinishedEvent) else e.observation.body.template
            for e in session.turn_round_events
            if getattr(e, "person", None) == _GEN and isinstance(e, (TurnFinishedEvent, ObservationPassedOnEvent))
        ]
        assert gens[-2:] == ["finished", "扉が壊れた"]
        assert "扉が壊れた" in [
            e.observation.body
            for e in session.short_term_memories.get(BeingId(_GEN.value)).unsummarized()
            if isinstance(e, Perception)
        ]

    def test_what_an_earlier_turn_caused_is_read_from_the_next_round(self) -> None:
        """1 人ずつ回すとき、先に回るゲンがふつうの声で話しても、あとに回るサヨが同じ巡りで選ぶプロンプトにその言葉は無く、次の巡りのプロンプトに 1 回だけ出る。サヨは、ゲンが話す前の場面を見て選んでいるため (#2738)。"""
        session = MineVillageSession(round_limit=2, delivers_world_events=True).started()
        answers = _AnswersByPerson(
            session, {_GEN: [_reply("speak", "g1", reach="ふつうの声で話す", content="灯りを点けよう")]}
        )

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        sayos = [prompt for person, prompt in answers.prompts if person == _SAYO]
        assert [prompt.count("ゲンが「灯りを点けよう」と言った。") for prompt in sayos] == [0, 1]


class TestBeingsTakingTurnsOneByOne:
    """BeingsTakingTurnsOneByOne が、4 人の Being に場面と選択肢を渡して行動を選ばせ、世界で確定させて結果を Being に返すことを保証する。"""

    def test_each_of_the_four_gets_a_scene_and_choices_every_round(self) -> None:
        """スタブの LLM で廃坑の山村 v2 を 2 巡り回すと、4 人に毎巡り 1 回ずつ、場面と行動の候補とツールが渡る (#2230 の完了条件)。"""
        session = MineVillageSession(round_limit=2, delivers_world_events=True).started()
        completion = ScriptedActionChoosing(_murmuring(8))

        stopped = session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))

        assert stopped == PlayStopped(RoundLimitReached())
        assert len(completion.calls) == 8
        for round_calls in (completion.calls[:4], completion.calls[4:]):
            assert len({call.messages[0]["content"] for call in round_calls}) == 4
        for call in completion.calls:
            assert "【現在地と周囲】" in call.messages[1]["content"]
            assert "【選べる操作】" in call.messages[1]["content"]
            assert "speak" in {tool["function"]["name"] for tool in call.tools}

    def test_listening_never_reaches_the_beings(self) -> None:
        """耳を澄ます行為は世界に残っているが、2 巡り回しても 4 人のどのツールの名前・説明にもプロンプトにも listen と「耳を澄ま」が出ない (#2305 まで)。"""
        session = MineVillageSession(round_limit=2, delivers_world_events=True).started()
        completion = ScriptedActionChoosing(_murmuring(8))

        session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))

        assert len(completion.calls) == 8
        for call in completion.calls:
            shown = repr(call.tools) + "".join(message["content"] for message in call.messages)
            assert "listen" not in shown and "耳を澄ま" not in shown

    def test_the_old_worlds_candidate_heading_never_reaches_the_beings(self) -> None:
        """廃坑の山村 v2 を 1 巡り回すと、4 人のどのツールの説明にもプロンプトにも、古い世界の見出し【現在選べる対象引数】と「いまできない:」の行の話が出ず、操作の決まりは【選べる操作】を指す (#2408)。"""
        session = MineVillageSession(round_limit=1).started()
        completion = ScriptedActionChoosing(_murmuring(4))

        session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))

        assert len(completion.calls) == 4
        for call in completion.calls:
            shown = repr(call.tools) + "".join(message["content"] for message in call.messages)
            assert "現在選べる対象引数" not in shown and "いまできない:" not in shown
            assert "操作は【選べる操作】に並んだものの中から選ぶこと。" in call.messages[0]["content"]

    def test_action_taken_answers_the_attempt_and_speaking_leaves_nothing_noticed(self) -> None:
        """1 巡り目に全員がふつうの声で「ふむ」と言うと、ゲンの試みに通った返事と行動の要約が結び付き、言い直しの観測は残らない。"""
        session = MineVillageSession(round_limit=1, delivers_world_events=True).started()

        session.play_rounds(session.beings_taking_turns(ScriptedActionChoosing(_murmuring(4))))(
            PlayRoundsCommand(WORLD)
        )

        [attempt] = _answered_attempts(session, _GEN)
        assert isinstance(attempt.response, AttemptTaken)
        assert (attempt.response.taken.accepted, attempt.response.taken.action_summary) == (
            True,
            "あなたは言った: 「ふむ」",
        )
        assert not any(
            isinstance(e, Perception) and isinstance(e.observation.route, OwnAction)
            for e in session.short_term_memories.get(BeingId(_GEN.value)).unsummarized()
        )

    def test_choosing_to_wait_skips_the_next_round(self) -> None:
        """1 巡り目にゲンだけが待つを選ぶと、2 巡り目はゲンを除く 3 人にだけ頼む。"""
        session = MineVillageSession(round_limit=2).started()
        order = _turn_order(session)
        first_round = [
            _reply("wait", "wait_gen") if person == _GEN else _murmur(f"murmur_{person.value}") for person in order
        ]
        completion = ScriptedActionChoosing([*first_round, *_murmuring(3)])

        session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))

        assert len(completion.calls) == 7

    def test_turn_without_a_tool_call_is_used_up_and_comes_back_next_round(self) -> None:
        """ゲンの LLM がツールを 1 つも呼ばなかったら、世界には何も送らず、そのターンは ChoseNoAction で終わり、次の巡りでまたゲンに頼む。"""
        session = MineVillageSession(round_limit=2).started()
        order = _turn_order(session)
        first_round = [
            ActionChoosingReply(tool_call=None) if person == _GEN else _murmur(f"murmur_{person.value}")
            for person in order
        ]
        completion = ScriptedActionChoosing([*first_round, *_murmuring(4)])

        session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))

        assert len(completion.calls) == 8
        assert [e.outcome for e in _finished_turns(session) if e.person == _GEN][0] == ChoseNoAction()
        assert [a.move.call_id for a in _answered_attempts(session, _GEN)] != []
        assert all(a.move.tool_name == "speak" for a in _answered_attempts(session, _GEN))

    def test_destination_not_offered_is_answered_with_the_worlds_guidance(self) -> None:
        """ゲンが行き先の候補に無い「北の坑道」へ行こうとすると、試みには失敗の結果として世界の案内が結び付く。"""
        session = MineVillageSession(round_limit=1).started()
        order = _turn_order(session)
        replies = [
            _reply("travel_to", "go_north", destination="北の坑道")
            if person == _GEN
            else _murmur(f"murmur_{person.value}")
            for person in order
        ]

        session.play_rounds(session.beings_taking_turns(ScriptedActionChoosing(replies)))(PlayRoundsCommand(WORLD))

        [attempt] = _answered_attempts(session, _GEN)
        assert not _accepted(attempt)
        assert "北の坑道" in str(_noticed_right_after(session, _GEN, attempt).body)

    def test_lift_started_by_gen_ends_the_world_and_stops_the_play(self) -> None:
        """鍵を持ったゲンが暗い乗り場の籠にいて、発電機が暖まっている。ゲンの Being がカンテラを灯し、灯を手に持ってから操作盤で昇降機を動かすと、世界が終わる。同じ巡りの残りの人には頼まず、WorldEnded で止まる (#2232 の完了条件)。"""
        session = MineVillageSession(delivers_world_events=True).started()
        session.scope.run(_ready_to_start_the_lift)
        completion = _AnswersByPerson(
            session,
            {
                _GEN: [
                    _reply("interact", "light", target="カンテラ", how="油を足して灯す"),
                    _reply("hold_item", "hold", item="カンテラの灯"),
                    _reply("interact", "start_lift", target="籠の操作盤", how="鍵を差して昇降機を動かす"),
                ]
            },
        )

        stopped = session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))

        assert stopped == PlayStopped(WorldEnded(), (DiscardedChoice(_SAYO, exchange=None, failure=None),))
        assert completion.asked[-1] == _GEN
        [lit, held, started] = _answered_attempts(session, _GEN)
        assert (started.move.call_id, _accepted(started)) == ("start_lift", True)

    def test_failed_llm_call_is_a_failed_turn_and_the_others_still_take_theirs(self) -> None:
        """ゲンの LLM の呼び出しが例外で落ちると、ゲンのターンは選べなかったターンとして残り、世界にも記憶にも何も入らず、同じ巡りの残りの人には頼む。"""
        session = MineVillageSession(round_limit=1).started()
        completion = _FailingFor(session, _GEN)

        session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))

        finished = [e for e in session.turn_round_events if isinstance(e, TurnFinishedEvent)]
        [gens] = [e for e in finished if e.person == _GEN]
        assert gens.outcome == ChoiceFailed("LlmApiCallException: no reply in 95 seconds")
        assert len(finished) == 4
        assert _answered_attempts(session, _GEN) == []

    def test_exception_other_than_a_failed_llm_call_stops_the_play(self) -> None:
        """ゲンが選ぶ途中で LLM の呼び出しの失敗でない例外 (世界の辻褄の検査の WorldInconsistentException) が出ると、選べなかったターンに数えず、巡りの外まで抜けて遊びが止まる。"""
        session = MineVillageSession(round_limit=1).started()
        completion = _FailingFor(session, _GEN, WorldInconsistentException("gen is dead but has no outcome"))

        with pytest.raises(WorldInconsistentException, match="gen is dead but has no outcome"):
            session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))


def _gen_in_the_office(session: WorldSession) -> None:
    facts = session.facts()
    session.aggregates().whereabouts().teleport(
        PersonBody(_GEN), facts.nouns().spot_of(SpotId("company_office")), facts.now()
    )


def _gens_recent_lines(session: MineVillageSession) -> list[str]:
    return [
        re.sub(r"^- \[[^]]*\] ", "", line)
        for line in recent_events_text(session.short_term_memories.get(BeingId("gen"))).split("\n")
    ]


class TestRefusalsReadAsPastEvents:
    """断られたことと選べなかったことが、自分の行動の行のすぐ後に、本人が見て分かった過去の出来事として出ることを保証する。"""

    def test_opening_the_open_safe_again_is_followed_by_the_past_tense_refusal(self) -> None:
        """事務所のゲンが金庫を 1907 で開け、もう一度開けようとすると、2 つ目の行動の行のすぐ後に「金庫の扉はもう開いていた。中は空だった。」が出る。"""
        session = MineVillageSession(delivers_world_events=True, round_limit=6).started()
        session.scope.run(_gen_in_the_office)
        open_safe = {"target": "金庫", "how": "番号を合わせて金庫を開ける", "code": "1907"}
        answers = _AnswersByPerson(
            session, {_GEN: [_reply("interact", "first", **open_safe), _reply("interact", "again", **open_safe)]}
        )

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        lines = _gens_recent_lines(session)
        second = [i for i, line in enumerate(lines) if line == "[行動] 「金庫」で番号を合わせて金庫を開ける"][1]
        assert lines[second + 1] == "金庫の扉はもう開いていた。中は空だった。"

    def test_choosing_a_destination_not_offered_shows_the_choice_and_the_past_tense_guidance(self) -> None:
        """ゲンが行き先の候補に無い「北の坑道」を選ぶと、行動の行は「「行く」で「北の坑道」を選んだ」になり、すぐ後に「「北の坑道」は選べなかった。」と、行き先に選べた隣の場所が出る (#2408)。"""
        session = MineVillageSession(round_limit=1).started()
        answers = _AnswersByPerson(session, {_GEN: [_reply("travel_to", "go_north", destination="北の坑道")]})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        lines = _gens_recent_lines(session)
        own = lines.index("[行動] 「行く」で「北の坑道」を選んだ")
        assert (
            lines[own + 1]
            == "「北の坑道」は選べなかった。「行き先」に選べるのは「鍛冶場」「鉱山会社の事務所」「倉庫」「南の横坑の奥」。"
        )

    def test_searching_again_while_searching_reads_as_an_attempt(self) -> None:
        """探している最中のゲンが、ささやかれて呼ばれたときにもう一度探そうとすると、2 つ目の行動の行は「この場所を探索しようとした」になり、すぐ後に手が離せなかったことが出る。「この場所を探索した」は最初の 1 回だけ出る (#2760)。"""
        session = MineVillageSession(delivers_world_events=True, round_limit=2).started()
        answers = _AnswersByPerson(
            session,
            {
                _GEN: [_reply("explore", "e1"), _reply("explore", "e2")],
                PersonId("sayo"): [_reply("speak", "s1", reach="ささやく", to="ゲン", content="そっちはどう？")],
            },
        )

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        lines = _gens_recent_lines(session)
        tried = lines.index("[行動] この場所を探索しようとした")
        assert lines[tried + 1] == "この場所を探している最中で、手が離せなかった。"
        assert lines.count("[行動] この場所を探索した") == 1


class TestWarningsAboutUnusedArguments:
    """BeingTurnSteps が、Being が世界に渡さなかった引数の警告と世界が使わなかった引数の警告を、行動の行のすぐ後に、この順で結果より先に並べることを保証する (#2459)。"""

    def test_details_warning_comes_before_the_worlds_warning_and_the_result(self) -> None:
        """事務所のゲンが、details の中に「事務机」、外に「金庫」と target を書き、余計な reason も添えて金庫を 1907 で開けると、行動の行のすぐ後に details の警告、reason の警告、開いた結果の順に並ぶ。"""
        session = MineVillageSession(round_limit=1).started()
        session.scope.run(_gen_in_the_office)
        open_safe = {
            "target": "金庫",
            "how": "番号を合わせて金庫を開ける",
            "code": "1907",
            "reason": "鍵を探す",
            "details": {"target": "事務机"},
        }
        answers = _AnswersByPerson(session, {_GEN: [_reply("interact", "open", **open_safe)]})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        lines = _gens_recent_lines(session)
        own = lines.index("[行動] 「金庫」で番号を合わせて金庫を開ける")
        assert lines[own + 2 : own + 4] == [
            "「target」を details の中と外の両方に書いたので、details の中の値は使わなかった。",
            "「操作する」の「番号を合わせて金庫を開ける」では「reason」を指定できないので、使わなかった。",
        ]
        assert lines[own + 1].startswith("  呼び出し: ") and lines[own + 4].startswith("ダイヤルが噛み合う音がして")


class TestArrivalComesBackAsOwnAction:
    """移動して着いたことが、着いた本人には目撃の文ではなく、自分の行為について知った観測として届くことを保証する。"""

    def test_gen_reads_setting_off_as_his_action_and_arriving_as_an_observation(self) -> None:
        """ゲンが南の横坑口から暗い南の横坑の奥へ移ると、次のターンの【直近の出来事】に、出発の行動の行と、着いたことの 1 行の観測が並ぶ。呼び出し: travel_to() と、自分を見分けられない「誰かがどこからかやって来た。」は無い。"""
        session = MineVillageSession(delivers_world_events=True, round_limit=3).started()
        answers = _AnswersByPerson(session, {_GEN: [_reply("travel_to", "t1", destination="南の横坑の奥")]})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        last_prompt = [prompt for person, prompt in answers.prompts if person == _GEN][-1]
        recent = last_prompt[last_prompt.index("【直近の出来事】") : last_prompt.index("【思い出せる出来事】")]
        assert "] [行動] 「南の横坑口」から「南の横坑の奥」へ向かって出発した\n" in recent
        assert "] 「南の横坑の奥」に着いた。\n" in recent
        assert "travel_to()" not in recent
        assert "[結果]" not in recent
        assert "やって来た" not in recent


class TestWhoIsAskedWhileOthersAct:
    """行為の最中の人は自分に向けたものがあったときだけ、待っている人は目立つ出来事で、次の巡りに頼まれることを保証する。"""

    _SAYO = PersonId("sayo")

    def _asked_in_round_two(self, gen_does: ActionChoosingReply, sayo_does: ActionChoosingReply) -> bool:
        session = MineVillageSession(delivers_world_events=True, round_limit=2).started()
        answers = _AnswersByPerson(session, {_GEN: [gen_does], self._SAYO: [sayo_does]})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        asked = answers.asked.count(_GEN)
        assert asked in (1, 2), f"gen must act in round one, asked {asked} times"
        return asked == 2

    def test_gen_searching_is_not_asked_when_sayo_searches_beside_him(self) -> None:
        """探している最中 (3 tick かかる) のゲンは、同じ場所でサヨが探すのを見ても、次の巡りに頼まれない。"""
        assert not self._asked_in_round_two(_reply("explore", "e1"), _reply("explore", "e2"))

    def test_gen_searching_is_asked_when_sayo_whispers_to_him(self) -> None:
        """探している最中のゲンも、サヨにささやかれれば (to=ゲン)、次の巡りに頼まれる。"""
        whisper = _reply("speak", "s1", reach="ささやく", to="ゲン", content="そっちはどう？")

        assert self._asked_in_round_two(_reply("explore", "e1"), whisper)

    def test_gen_waiting_is_woken_when_sayo_searches_beside_him(self) -> None:
        """待つを選んだゲンは、同じ場所でサヨが探すのを見ると (目立つ出来事)、次の巡りに頼まれる。"""
        assert self._asked_in_round_two(_reply("wait", "w1"), _reply("explore", "e2"))

    def test_gen_searching_is_skipped_with_the_reason_in_the_round_opened_event(self) -> None:
        """サヨが探すのを見ただけの探している最中のゲンは、2 巡り目の RoundOpenedEvent に「行為の最中で、自分に向けたものが無い」と飛ばした理由が残る。"""
        session = MineVillageSession(delivers_world_events=True, round_limit=2).started()
        answers = _AnswersByPerson(session, {_GEN: [_reply("explore", "e1")], self._SAYO: [_reply("explore", "e2")]})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        second = [e for e in session.turn_round_events if isinstance(e, RoundOpenedEvent) and e.round == 2]
        assert [s for s in second[0].skipped if s.person == _GEN] == [
            SkippedTurn(_GEN, TurnSkipReason.IN_THE_MIDDLE_OF_ACTION_AND_NOT_ADDRESSED)
        ]


def _bring_haru_to_the_south_adit_mouth(session: WorldSession) -> None:
    facts, world = session.facts(), session.aggregates()
    world.whereabouts().teleport(
        PersonBody(PersonId("haru")), facts.nouns().spot_of(SpotId("south_adit_mouth")), facts.now()
    )


class TestWordsReachThoseNearby:
    """同じ場所で話した言葉が、見える文に押しのけられず、声をはっきり聞いた人に届くことを保証する。"""

    _SAYO = PersonId("sayo")

    def _perceived_by(self, person: PersonId, session: MineVillageSession) -> list[str]:
        return [
            e.observation.body
            for e in session.short_term_memories.get(BeingId(person.value)).unsummarized()
            if isinstance(e, Perception)
        ]

    def test_gen_hears_what_sayo_says_beside_him(self) -> None:
        """同じ場所でサヨがふつうの声で「灯りを点けよう」と言うと、ゲンには「サヨが「灯りを点けよう」と言った。」が届き、「サヨが何か話している。」は届かない。"""
        session = MineVillageSession(delivers_world_events=True, round_limit=1).started()
        answers = _AnswersByPerson(
            session, {self._SAYO: [_reply("speak", "s1", reach="ふつうの声で話す", content="灯りを点けよう")]}
        )

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        heard = self._perceived_by(_GEN, session)
        assert "サヨが「灯りを点けよう」と言った。" in heard
        assert "サヨが何か話している。" not in heard

    def test_gen_hears_what_sayo_whispers_to_him(self) -> None:
        """サヨがゲンに「秘密だ」とささやくと、ゲンには「サヨが「秘密だ」とささやいた。」が届き、「サヨがあなたに顔を寄せた。」は届かない。"""
        session = MineVillageSession(delivers_world_events=True, round_limit=1).started()
        answers = _AnswersByPerson(
            session, {self._SAYO: [_reply("speak", "w1", reach="ささやく", to="ゲン", content="秘密だ")]}
        )

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        heard = self._perceived_by(_GEN, session)
        assert "サヨが「秘密だ」とささやいた。" in heard
        assert "サヨがあなたに顔を寄せた。" not in heard

    def test_haru_beside_them_sees_only_that_sayo_whispered(self) -> None:
        """同じ場所にいるハルには、サヨがゲンにささやいた言葉は届かず、いまどおり「…が…に何かささやいた。」の見える文が届く。"""
        session = MineVillageSession(delivers_world_events=True, round_limit=1).started()
        session.scope.run(_bring_haru_to_the_south_adit_mouth)
        answers = _AnswersByPerson(
            session, {self._SAYO: [_reply("speak", "w1", reach="ささやく", to="ゲン", content="秘密だ")]}
        )

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        heard = self._perceived_by(PersonId("haru"), session)
        assert any(body.endswith("に何かささやいた。") for body in heard)
        assert not any("秘密だ" in body for body in heard)


class TestChoicesWhileInTheMiddleOfAnAction:
    """行為の最中に呼ばれた人には、行動ごといまできない理由を書かず、身体の状態にいましていることを出すことを保証する。"""

    def test_gen_called_while_searching_sees_no_reason_why_he_cannot_search(self) -> None:
        """探している最中 (3 tick かかる) のゲンがサヨにささやかれて呼ばれても、【選べる操作】に「手が離せない」は出ない。"""
        session = MineVillageSession(delivers_world_events=True, round_limit=2).started()
        answers = _AnswersByPerson(
            session,
            {
                _GEN: [_reply("explore", "e1")],
                PersonId("sayo"): [_reply("speak", "s1", reach="ささやく", to="ゲン", content="そっちはどう？")],
            },
        )

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        gen = [prompt for person, prompt in answers.prompts if person == _GEN]
        assert len(gen) == 2
        table = gen[1][gen[1].index("【選べる操作】") :]
        assert "手が離せない" not in table

    def test_gen_called_while_searching_sees_what_he_is_doing_in_his_body_state(self) -> None:
        """探している最中のゲンがサヨにささやかれて呼ばれると、身体の状態に「いましていること: この場所を探している (… ごろまで)」が出る。1 巡り目には出ない。"""
        session = MineVillageSession(delivers_world_events=True, round_limit=2).started()
        answers = _AnswersByPerson(
            session,
            {
                _GEN: [_reply("explore", "e1")],
                PersonId("sayo"): [_reply("speak", "s1", reach="ささやく", to="ゲン", content="そっちはどう？")],
            },
        )

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        first, second = [prompt for person, prompt in answers.prompts if person == _GEN]
        assert "いましていること" not in first
        body = second[second.index("身体の状態:") : second.index("【選べる操作】")]
        assert "  いましていること: この場所を探している (" in body and "ごろまで)" in body


class TestBelongingsComingAndGoing:
    """持ち物が増えたり減ったりしたことが、本人にだけ品物の名前つきで届くことを保証する。"""

    def test_lighting_the_lamp_tells_gen_only_the_flame_came(self) -> None:
        """ゲンがカンテラに油を足して灯すと、ゲンの【直近の出来事】には「カンテラの灯を手に入れた。」だけが出て、油を手放した行は出ず、サヨには届かない (#2377)。"""
        session = MineVillageSession(delivers_world_events=True, round_limit=4).started()
        answers = _AnswersByPerson(session, {_GEN: [_reply("interact", "l1", target="カンテラ", how="油を足して灯す")]})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        gen = [prompt for person, prompt in answers.prompts if person == _GEN][-1]
        sayo = [prompt for person, prompt in answers.prompts if person == PersonId("sayo")][-1]
        recent = gen[gen.index("【直近の出来事】") : gen.index("【思い出せる出来事】")]
        assert "カンテラの灯を手に入れた。" in recent
        assert "捨てました" not in recent and "手放した" not in recent and "カンテラの油を" not in recent
        assert "を手に入れた。" not in sayo

    def test_handing_the_oil_to_sayo_tells_each_side_at_the_time_it_happened(self) -> None:
        """2 巡り目 (0:30) にゲンがサヨへカンテラの油を渡すと、サヨには「[Day 1 深夜 0:30] カンテラの油を手に入れた。」が届き、ゲンには油を手放した行が出ない (#2377)。"""
        session = MineVillageSession(delivers_world_events=True, round_limit=4).started()
        answers = _AnswersByPerson(
            session,
            {_GEN: [_murmur("l0"), _reply("give_item", "g1", to="サヨ", item="カンテラの油")]},
        )

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        gen = [prompt for person, prompt in answers.prompts if person == _GEN][-1]
        sayo = [prompt for person, prompt in answers.prompts if person == PersonId("sayo")][-1]
        assert "- [Day 1 深夜 0:30] カンテラの油を手に入れた。" in sayo
        assert "カンテラの油を手に入れた" not in gen and "捨てました" not in gen and "手放した" not in gen


class TestBodyChangeSinceTheLastScene:
    """身体の状態の「、前回 ±N」が、その人に前に渡した場面の値からの増減になることを保証する。"""

    def test_hunger_grown_between_two_scenes_is_written_as_the_change(self) -> None:
        """1 巡り目のゲンの場面には「前回」が無く、時間が進んで空腹が増えた 2 巡り目の場面の空腹の行は、古い run と同じく値のかっこの外に「、前回 +N」が付く (例: 「空腹: 問題なし（1/100）、前回 +1」)。"""
        session = MineVillageSession(round_limit=2).started()
        answers = _AnswersByPerson(session, {})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        first, second = [prompt for person, prompt in answers.prompts if person == _GEN][:2]
        hunger_line = next(line for line in second.splitlines() if line.startswith("  空腹: "))
        assert "前回" not in first
        assert re.fullmatch(r"  空腹: \S+（\d+/\d+）、前回 \+\d+", hunger_line)


class TestMemoOfferedToBeings:
    """新しい世界が Being にメモの引数を出し、書いたメモが次のターンの【メモ】に出ることを保証する。"""

    def test_first_prompt_explains_the_memo_and_every_action_takes_it(self) -> None:
        """1 ターン目から、システムプロンプトに古い run と同じ【メモの書き方】が出て、思い出す道具と目次を直す道具を除く行動のツールはどれも memo の引数を持つ。"""
        session = MineVillageSession(round_limit=1, delivers_world_events=True).started()
        completion = ScriptedActionChoosing(_murmuring(4))

        session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))

        first = completion.calls[0]
        assert (
            "【メモの書き方】\n- 行動のツールの `memo` に、あとで使いたいことを書ける。" in first.messages[0]["content"]
        )
        actions = [
            tool for tool in first.tools if tool["function"]["name"] not in {"episode_recall", "episode_revise_index"}
        ]
        assert actions and all("memo" in tool["function"]["parameters"]["properties"] for tool in actions)

    def test_memo_written_with_an_action_appears_in_the_next_turn(self) -> None:
        """ゲンが一言つぶやくついでにやることを書くと、次のターンの【メモ】のやることにその文が出る。"""
        session = MineVillageSession(round_limit=2, delivers_world_events=True).started()
        todo = {"do": "add", "kind": "todo", "text": "倉庫でカンテラの油を探す"}
        answers = _AnswersByPerson(
            session, {_GEN: [_reply("speak", "l1", reach="ふつうの声で話す", content="ふむ", memo=[todo])]}
        )

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        first, second = [prompt for person, prompt in answers.prompts if person == _GEN]
        assert "倉庫でカンテラの油を探す" not in first
        memo = second[second.index("【メモ】") : second.index("【現在地と周囲】")]
        assert "やること (1/5 件):" in memo and "倉庫でカンテラの油を探す" in memo

    def test_provenance_on_a_person_memo_is_dropped_and_told_in_recent_events(self) -> None:
        """ゲンが人についてのメモに出どころを付けて書くと、次のターンの【メモ】に文だけが出て、【直近の出来事】に出どころは分かったことにだけ残ると出る (#2403)。"""
        session = MineVillageSession(round_limit=2, delivers_world_events=True).started()
        person = {
            "do": "add",
            "kind": "person",
            "text": "サヨは事務所の金庫が空だったと言う",
            "source": "heard",
            "certainty": "sure",
            "from": "サヨ",
        }
        answers = _AnswersByPerson(
            session, {_GEN: [_reply("speak", "l1", reach="ふつうの声で話す", content="ふむ", memo=[person])]}
        )

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        second = [prompt for who, prompt in answers.prompts if who == _GEN][1]
        memo = second[second.index("【メモ】") : second.index("【現在地と周囲】")]
        assert "] サヨは事務所の金庫が空だったと言う\n" in memo
        assert (
            "メモ: 「人についてのメモに「サヨは事務所の金庫が空だったと言う」を書く」は書いた（出どころは分かったことにだけ残る）"
            in second
        )


class TestEpisodesWrittenWhileTakingTurns:
    """遊びの進行がターンごとに Being のターンを終え、範囲が埋まると裏で書いたエピソードが次の場面に出て、終わりに残りも書かれることを保証する。"""

    def test_first_prompt_offers_recalling_and_explains_the_index(self) -> None:
        """1 ターン目から、思い出す道具 episode_recall が出て、【渡される文面の読み方】に古い run と同じ目次の読み方の行が出る。"""
        session = MineVillageSession(round_limit=1, delivers_world_events=True).started()
        completion = ScriptedActionChoosing(_murmuring(4))

        session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))

        first = completion.calls[0]
        assert "episode_recall" in {tool["function"]["name"] for tool in first.tools}
        assert (
            "- 【思い出せる出来事】は、自分が昔の出来事を書き残した記憶の目次である。"
            "本文は `episode_recall` で呼び名を指定して思い出したときだけ読める。目次の一行だけから細部を補わない。"
        ) in first.messages[0]["content"]

    def test_episode_written_when_the_range_fills_appears_in_a_later_index(self) -> None:
        """ゲンが 20 回行動して短期記憶の範囲が埋まると、裏で書いたゲンのエピソードが、書き終わったあとの場面の【思い出せる出来事】に出る。

        裏のスレッドの速さに頼らないよう、20 巡りのあとで書き終わるのを待ってから、ゲンにもう 1 ターン頼む。
        """
        session = MineVillageSession(round_limit=20, delivers_world_events=True).started()
        answers = _AnswersByPerson(session, {})
        next_turn = ScriptedActionChoosing(_murmuring(1))
        try:
            session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))
            assert session.memory_writing.finish(BeingId(_GEN.value)) is True
            rounds = session.turn_rounds.get(WORLD)
            rounds.open_round({_GEN: FreeToAct()})
            session.turn_rounds.save(rounds)
            list(session.beings_taking_turns(next_turn).take_turns([_GEN]))
        finally:
            session.memory_writing.shutdown()

        gens = [prompt for person, prompt in answers.prompts if person == _GEN]
        later = next_turn.calls[0].messages[1]["content"]
        assert len(gens) == 20 and all("ゲンの記憶" not in prompt for prompt in gens)
        assert "ゲンの記憶" in later[later.index("【思い出せる出来事】") : later.index("【メモ】")]
        assert session.memory_writing.failures() == {}

    def test_ending_the_session_writes_what_was_not_yet_written(self) -> None:
        """2 巡りで終えると、4 人それぞれの、まだまとめていない出来事が 1 件ずつエピソードになる。"""
        session = MineVillageSession(round_limit=2, delivers_world_events=True).started()
        session.play_rounds(session.beings_taking_turns(ScriptedActionChoosing(_murmuring(8))))(
            PlayRoundsCommand(WORLD)
        )

        session.ended()

        for person in _turn_order(session):
            [episode] = session.episodes.list_by_being(BeingId(person.value))
            assert episode.environment_name == "廃坑の山村" and "ふむ" in episode.body


class TestRevisingTheIndexWhileTakingTurns:
    """新しい世界で、Being が目次を直すツールを選ぶと、世界に行為を渡さずに目次が直ることを保証する (#2261 の完了条件)。"""

    def test_gen_revises_the_index_of_an_episode_and_the_world_sees_no_action(self) -> None:
        """ゲンが目次の「金庫の番号を聞いた」を「井戸でサヨと話した」に直すと、目次が直り、ゲンの行為は世界に渡らず、そのターンは ChoseNoAction で終わる。"""
        session = MineVillageSession(round_limit=1, delivers_world_events=True).started()
        gen = BeingId(_GEN.value)
        episode = Episode.write(
            being_id=gen,
            episode_id="3f2a7b00-0000-4000-8000-00000000abcd",
            environment_name="廃坑の山村",
            written_turn=0,
            index=EpisodeIndex(summary="金庫の番号を聞いた", recall_when="金庫の話が出たとき"),
            body="サヨと井戸で話した。",
        )
        session.episodes.add(episode)
        revise = _reply(
            "episode_revise_index",
            "r1",
            handle=episode.handle,
            about="井戸でサヨと話した",
            recall_when="井戸の話が出たとき",
            inner_thought="目次が違っていた",
        )
        answers = _AnswersByPerson(session, {_GEN: [revise]})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        revised = session.episodes.find_by_handle(gen, episode.handle)
        assert revised is not None and revised.index.summary == "井戸でサヨと話した"
        [attempt] = _answered_attempts(session, _GEN)
        assert attempt.move.tool_name == "episode_revise_index"
        assert _accepted(attempt)
        assert [e.outcome for e in _finished_turns(session) if e.person == _GEN] == [ChoseNoAction()]


_PEOPLE_BY_NAME = {"ハル": PersonId("haru"), "ミオ": PersonId("mio"), "ゲン": _GEN, "サヨ": PersonId("sayo")}
_MIO, _SAYO = PersonId("mio"), PersonId("sayo")


def _finished_turns(session: MineVillageSession) -> list[TurnFinishedEvent]:
    return [e for e in session.turn_round_events if isinstance(e, TurnFinishedEvent)]


def _has_finished(session: MineVillageSession, person: PersonId, *, times: int = 1) -> Callable[[], bool]:
    return lambda: sum(1 for e in _finished_turns(session) if e.person == person) >= times


@dataclass(frozen=True)
class _Planned:
    reply: ActionChoosingReply | Exception
    returns_after: Callable[[], bool] | None = None


class _ThinkingAtOnce(ActionChoosingCompletion):
    """人柄の名前で誰の呼び出しかを見分け、決めた条件が揃うまで返事を返さない。並べて呼ばれないと条件が揃わず、時間切れで落ちる。"""

    def __init__(
        self,
        answers: dict[PersonId, list[_Planned]],
        *,
        late: Callable[[PersonId], _Planned | None] = lambda person: None,
    ) -> None:
        self._answers = answers
        self._late = late
        self._lock = threading.Lock()
        self.asked: list[PersonId] = []
        self.prompts: list[tuple[PersonId, str]] = []
        self.timed_out: list[PersonId] = []

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        found = re.search(r"あなたは(.+?)、", messages[0]["content"])
        assert found is not None
        person = _PEOPLE_BY_NAME[found.group(1)]
        with self._lock:
            self.asked.append(person)
            self.prompts.append((person, messages[-1]["content"]))
            planned = self._answers.get(person, [])
            plan = self._late(person) or (
                planned.pop(0) if planned else _Planned(_murmur(f"murmur_{person.value}_{len(self.asked)}"))
            )
        if plan.returns_after is not None:
            deadline = time.monotonic() + 5.0
            while not plan.returns_after():
                if time.monotonic() > deadline:
                    self.timed_out.append(person)
                    raise AssertionError(f"{person.value} was not asked at the same time as the others")
                time.sleep(0.005)
        if isinstance(plan.reply, Exception):
            raise plan.reply
        return plan.reply


class TestBeingsTakingTurnsAtOnce:
    """BeingsTakingTurnsAtOnce が、ターンのある全員に同時に考えさせ、返事が返った順に世界で確定させることを保証する。"""

    def test_quicker_reply_is_carried_out_first_and_keeps_its_order(self) -> None:
        """ゲンの返事がミオの行為の確定まで返らないとき、ミオの行為が先に確定し、TurnFinishedEvent の順もミオがゲンより前になる。"""
        session = MineVillageSession(round_limit=1).started()
        completion = _ThinkingAtOnce({_GEN: [_Planned(_murmur("gen"), returns_after=_has_finished(session, _MIO))]})

        session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))
        assert completion.timed_out == []

        order = {e.person: e.order for e in _finished_turns(session)}
        assert order[_MIO] < order[_GEN]
        assert len(order) == 4

    def test_what_gen_perceived_while_choosing_comes_after_his_own_result(self) -> None:
        """隣のサヨの言葉がゲンの考えているあいだに確定すると、ゲンの短期記憶には自分の試みと結果のあとに、サヨの言葉が並ぶ。"""
        session = MineVillageSession(round_limit=1, delivers_world_events=True).started()
        speak = _reply("speak", "sayo_speaks", reach="ふつうの声で話す", content="灯りを点けよう")
        completion = _ThinkingAtOnce(
            {
                _SAYO: [_Planned(speak)],
                _GEN: [_Planned(_murmur("gen"), returns_after=_has_finished(session, _SAYO))],
            }
        )

        session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))
        assert completion.timed_out == []

        gens = session.short_term_memories.get(BeingId("gen")).unsummarized()
        kinds = [
            "own" if isinstance(e, Attempt) else e.observation.body
            for e in gens
            if isinstance(e, Attempt) or (isinstance(e, Perception) and "灯りを点けよう" in e.observation.body)
        ]
        assert kinds == ["own", "サヨが「灯りを点けよう」と言った。"]
        [attempt] = _answered_attempts(session, _GEN)
        assert attempt.move.call_id == "gen"

    def test_gens_recent_events_show_his_action_then_what_he_noticed_then_what_was_held(self) -> None:
        """サヨの言葉がゲンの考えているあいだに同じ時に確定すると、ゲンの【直近の出来事】は、自分の行動、それについて知ったこと、サヨの言葉の順に並ぶ。"""
        session = MineVillageSession(round_limit=1, delivers_world_events=True).started()
        speak = _reply("speak", "sayo_speaks", reach="ふつうの声で話す", content="灯りを点けよう")
        lamp = _reply("interact", "gen_lights_the_lamp", target="カンテラ", how="油を足して灯す")
        completion = _ThinkingAtOnce(
            {
                _SAYO: [_Planned(speak)],
                _GEN: [_Planned(lamp, returns_after=_has_finished(session, _SAYO))],
            }
        )

        session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))
        assert completion.timed_out == []

        lines = recent_events_text(session.short_term_memories.get(BeingId("gen"))).split("\n")
        own = lines.index("- [Day 1 深夜 0:00] [行動] 「カンテラ」で油を足して灯す")
        assert lines[own + 1 : own + 3] == [
            '  呼び出し: interact(target="カンテラ", how="油を足して灯す")',
            "- [Day 1 深夜 0:00] カンテラに油を足して火を入れた。灯を手に持てば足もとが明るくなりそうだった。",
        ]
        assert lines.index("- [Day 1 深夜 0:00] サヨが「灯りを点けよう」と言った。") > own + 2

    def test_gen_who_chose_to_wait_is_woken_by_what_happened_while_he_was_choosing(self) -> None:
        """ゲンが考えているあいだに隣でサヨが探し始めると (目立つ出来事)、ゲンが待つを選んでも、次の巡りにまた頼まれる。"""
        session = MineVillageSession(round_limit=2, delivers_world_events=True).started()
        completion = _ThinkingAtOnce(
            {
                _SAYO: [_Planned(_reply("explore", "sayo_explores"))],
                _GEN: [_Planned(_reply("wait", "gen_waits"), returns_after=_has_finished(session, _SAYO))],
            }
        )

        session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))
        assert completion.timed_out == []

        assert completion.asked.count(_GEN) == 2

    def test_failed_call_is_a_failed_turn_and_the_others_still_take_theirs(self) -> None:
        """ゲンの呼び出しが例外で落ちても、ほかの 3 人の行為は確定し、ゲンのターンは選べなかったターンとして残る。"""
        session = MineVillageSession(round_limit=1).started()
        completion = _ThinkingAtOnce(
            {_GEN: [_Planned(ActionChoosingCallFailed("LlmApiCallException: no reply in 95 seconds"))]}
        )

        session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))
        assert completion.timed_out == []

        outcomes = {e.person: e.outcome for e in _finished_turns(session)}
        assert outcomes.pop(_GEN) == ChoiceFailed("LlmApiCallException: no reply in 95 seconds")
        assert len(outcomes) == 3 and _answered_attempts(session, _GEN) == []

    def test_exception_other_than_a_failed_llm_call_stops_the_play(self) -> None:
        """並べて考える途中のゲンに LLM の呼び出しの失敗でない例外 (世界の辻褄の検査の WorldInconsistentException) が出ると、選べなかったターンに数えず、巡りの外まで抜けて遊びが止まる。"""
        session = MineVillageSession(round_limit=1).started()
        completion = _ThinkingAtOnce({_GEN: [_Planned(WorldInconsistentException("gen is dead but has no outcome"))]})

        with pytest.raises(WorldInconsistentException, match="gen is dead but has no outcome"):
            session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))

    def test_what_gen_perceives_from_his_own_action_reaches_him_before_his_turn_ends(self) -> None:
        """ゲンがカンテラを灯すと、自分の行為で届いた「カンテラの灯を手に入れた。」は預からず、ゲンのターンを終えるより前に渡る。"""
        session = MineVillageSession(round_limit=1, delivers_world_events=True).started()
        session.scope.run(_ready_to_start_the_lift)
        completion = _ThinkingAtOnce(
            {_GEN: [_Planned(_reply("interact", "light", target="カンテラ", how="油を足して灯す"))]}
        )

        session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))
        assert completion.timed_out == []

        gens = [
            "finished" if isinstance(e, TurnFinishedEvent) else e.observation.body.template
            for e in session.turn_round_events
            if getattr(e, "person", None) == _GEN and isinstance(e, (TurnFinishedEvent, ObservationPassedOnEvent))
        ]
        assert gens.index("カンテラの灯を手に入れた。") < gens.index("finished")

    def _world_ending_while_mio_thinks(self) -> tuple[MineVillageSession, object]:
        session = MineVillageSession(delivers_world_events=True).started()
        session.scope.run(_ready_to_start_the_lift)
        noted = {"do": "add", "kind": "todo", "text": "籠の様子を見る"}

        def mio_waits_in_the_round_gen_starts_the_lift(person: PersonId) -> _Planned | None:
            opened = [e for e in session.turn_round_events if isinstance(e, RoundOpenedEvent)][-1]
            if person != _MIO or _GEN not in opened.due or not _has_finished(session, _GEN, times=2)():
                return None
            return _Planned(
                _reply("speak", "mio_late", reach="ふつうの声で話す", content="待って", memo=[noted]),
                returns_after=_has_finished(session, _GEN, times=3),
            )

        completion = _ThinkingAtOnce(
            {
                _GEN: [
                    _Planned(_reply("interact", "light", target="カンテラ", how="油を足して灯す")),
                    _Planned(_reply("hold_item", "hold", item="カンテラの灯")),
                    _Planned(_reply("interact", "start_lift", target="籠の操作盤", how="鍵を差して昇降機を動かす")),
                ]
            },
            late=mio_waits_in_the_round_gen_starts_the_lift,
        )
        stopped = session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))
        assert completion.timed_out == []
        return session, stopped

    def test_choice_returned_after_the_world_ended_is_discarded_with_its_exchange(self) -> None:
        """ゲンが昇降機を動かして世界が終わったあとに返ったミオの選択は、世界に送られず、LLM とのやりとりごと WorldEnded に残る。"""
        _, stopped = self._world_ending_while_mio_thinks()

        assert isinstance(stopped.reason, WorldEnded)
        [mios] = [d for d in stopped.discarded if d.person == _MIO]
        assert mios.exchange is not None and mios.failure is None
        call = mios.exchange.replies[-1].tool_call
        assert call is not None and call.call_id == "mio_late"

    def test_discarded_choice_leaves_nothing_in_memory_or_memo(self) -> None:
        """世界が終わって捨てたミオの選択は、ミオの短期記憶にも、添えたメモにも残らない。"""
        session, _ = self._world_ending_while_mio_thinks()

        mios = session.short_term_memories.get(BeingId("mio")).unsummarized()
        assert "mio_late" not in [e.move.call_id for e in mios if isinstance(e, Attempt)]
        assert session.memo_books.get(BeingId("mio")).memos == ()


class _AnsweringInTurn(ActionChoosingCompletion):
    """並べて呼ばれても、自分より前の人のターンがすべて終わるまで返事を返さない。答えが None の人は LLM の呼び出しの失敗で落ち、決めていない人はふつうの声で一言つぶやく。"""

    def __init__(self, session: MineVillageSession, answers: dict[PersonId, list[ActionChoosingReply | None]]) -> None:
        self._session = session
        self._answers = answers
        self.prompts: dict[PersonId, list[str]] = {person: [] for person in _PEOPLE_BY_NAME.values()}

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        found = re.search(r"あなたは(.+?)、", messages[0]["content"])
        assert found is not None
        person = _PEOPLE_BY_NAME[found.group(1)]
        self.prompts[person].append(messages[-1]["content"])
        planned = self._answers.get(person, [])
        reply = planned.pop(0) if planned else _murmur(f"murmur_{person.value}_{len(self.prompts[person])}")
        deadline = time.monotonic() + 5.0
        while self._first_remaining() != person:
            assert time.monotonic() < deadline, f"{person.value} was kept waiting for the others"
            time.sleep(0.002)
        if reply is None:
            raise ActionChoosingCallFailed("no reply")
        return reply

    def _first_remaining(self) -> PersonId:
        opened = [e for e in self._session.turn_round_events if isinstance(e, RoundOpenedEvent)][-1]
        finished = {e.person for e in _finished_turns(self._session) if e.round == opened.round}
        return next(person for person in opened.due if person not in finished)


@dataclass(frozen=True)
class _WhatCameOfThePlay:
    prompts: dict[PersonId, list[str]]
    turns: list[tuple[int, PersonId, int, object]]
    memories: dict[PersonId, tuple[object, ...]]
    reason: object
    discarded: list[PersonId]


class TestOneByOneDiffersFromAtOnceOnlyInWhoAnswersFirst:
    """BeingsTakingTurnsOneByOne が、BeingsTakingTurnsAtOnce で全員の返事が順番どおりに返ったときと、同じプロンプト・ターン・記憶・止まり方になることを保証する (#2738)。"""

    def _play(
        self,
        at_once: bool,
        answers: dict[PersonId, list[ActionChoosingReply | None]],
        *,
        rounds: int,
        prepare: Callable[[WorldSession], None] | None = None,
    ) -> _WhatCameOfThePlay:
        session = MineVillageSession(round_limit=rounds, delivers_world_events=True).started()
        if prepare is not None:
            session.scope.run(prepare)
        completion = _AnsweringInTurn(session, {person: list(replies) for person, replies in answers.items()})
        takers = session.beings_taking_turns_at_once if at_once else session.beings_taking_turns
        stopped = session.play_rounds(takers(completion))(PlayRoundsCommand(WORLD))
        return _WhatCameOfThePlay(
            prompts=completion.prompts,
            turns=[(e.round, e.person, e.order, e.outcome) for e in _finished_turns(session)],
            memories={
                person: session.short_term_memories.get(BeingId(person.value)).unsummarized()
                for person in _PEOPLE_BY_NAME.values()
            },
            reason=stopped.reason,
            discarded=[choice.person for choice in stopped.discarded],
        )

    def test_rounds_where_some_calls_fail_come_out_the_same(self) -> None:
        """1 巡り目にゲンが話し、そのあとサヨの呼び出しが落ち、2 巡り目にゲンの呼び出しが落ちてサヨが待つを選ぶ 4 巡りは、どちらの回し方でも同じになる。サヨは、落ちた次の巡りでゲンの言葉を読む。"""
        answers: dict[PersonId, list[ActionChoosingReply | None]] = {
            _GEN: [_reply("speak", "g1", reach="ふつうの声で話す", content="灯りを点けよう"), None],
            _SAYO: [None, _reply("wait", "s2")],
        }

        one_by_one, at_once = (self._play(way, answers, rounds=4) for way in (False, True))

        assert one_by_one == at_once
        failed = [(at, person) for at, person, _, outcome in one_by_one.turns if isinstance(outcome, ChoiceFailed)]
        assert failed == [(1, _SAYO), (2, _GEN)]
        assert ["灯りを点けよう" in prompt for prompt in one_by_one.prompts[_SAYO][:2]] == [False, True]

    def test_round_cut_short_by_the_world_ending_comes_out_the_same(self) -> None:
        """3 巡り目にゲンが昇降機を動かして世界が終わると、どちらの回し方でも、残っていたサヨの選択は捨てられ、サヨの記憶に 3 巡り目の行動は残らない。"""
        answers: dict[PersonId, list[ActionChoosingReply | None]] = {
            _GEN: [
                _reply("interact", "light", target="カンテラ", how="油を足して灯す"),
                _reply("hold_item", "hold", item="カンテラの灯"),
                _reply("interact", "start_lift", target="籠の操作盤", how="鍵を差して昇降機を動かす"),
            ]
        }

        one_by_one, at_once = (
            self._play(way, answers, rounds=20, prepare=_ready_to_start_the_lift) for way in (False, True)
        )

        assert (one_by_one.reason, one_by_one.discarded) == (WorldEnded(), [_SAYO])
        assert (at_once.reason, at_once.discarded) == (WorldEnded(), [_SAYO])
        assert (one_by_one.turns, one_by_one.memories) == (at_once.turns, at_once.memories)


class TestNoTurnOnTheWay:
    """移動の途中の人には、考えているあいだに自分に向けたものが届いていても着くまでターンを回さず、着いてから届いたものを読ませることを保証する。"""

    def _gen_sets_off_while_sayo_whispers(self) -> tuple[MineVillageSession, _ThinkingAtOnce]:
        session = MineVillageSession(round_limit=4, delivers_world_events=True).started()
        whisper = _reply("speak", "sayo_whispers", reach="ささやく", to="ゲン", content="倉庫に缶があるはずだ")
        completion = _ThinkingAtOnce(
            {
                _SAYO: [_Planned(whisper)],
                _GEN: [
                    _Planned(
                        _reply("travel_to", "gen_goes", destination="倉庫"), returns_after=_has_finished(session, _SAYO)
                    )
                ],
            }
        )
        session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))
        assert completion.timed_out == []
        return session, completion

    def _skipped_gen(self, session: MineVillageSession) -> dict[int, tuple[SkippedTurn, ...]]:
        return {
            e.round: tuple(s for s in e.skipped if s.person == _GEN)
            for e in session.turn_round_events
            if isinstance(e, RoundOpenedEvent)
        }

    def test_gen_whispered_to_while_setting_off_is_skipped_on_the_way_with_its_own_reason(self) -> None:
        """ゲンが考えているあいだにサヨにささやかれ、気づかずに倉庫 (3 tick 先) へ向かうと、2 巡り目と 3 巡り目の RoundOpenedEvent に「移動の途中」の理由で飛ばされたことが残り、4 巡り目には飛ばされない。"""
        session, _ = self._gen_sets_off_while_sayo_whispers()

        skipped = self._skipped_gen(session)
        on_the_way = (SkippedTurn(_GEN, TurnSkipReason.TRAVELLING_BETWEEN_SPOTS),)
        assert skipped == {1: (), 2: on_the_way, 3: on_the_way, 4: ()}

    def test_gen_reads_the_whisper_in_the_turn_after_arriving(self) -> None:
        """同じ場面で、ゲンが頼まれるのは出発した 1 巡り目と着いた 4 巡り目の 2 回だけで、4 巡り目のプロンプトの【直近の出来事】に、サヨのささやきと倉庫に着いたことが出る。"""
        _, completion = self._gen_sets_off_while_sayo_whispers()

        assert completion.asked.count(_GEN) == 2
        last_prompt = [prompt for person, prompt in completion.prompts if person == _GEN][-1]
        recent = last_prompt[last_prompt.index("【直近の出来事】") : last_prompt.index("【思い出せる出来事】")]
        assert "] サヨが「倉庫に缶があるはずだ」とささやいた。\n" in recent
        assert "] 「倉庫」に着いた。\n" in recent


class _StoreRoadClosesAfterGen(_AnswersByPerson):
    """1 巡り目のサヨに頼む前に、倉庫と南の横坑口の道を無くす。ゲンはその前に倉庫へ向かって出発している。"""

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        if self._session.turn_rounds.get(WORLD).due_turns()[0] == _SAYO and not any(p == _SAYO for p in self.asked):
            self._session.scope.run(_remove_the_store_road)
        return super().choose_action(messages, tools, reasoning_off=reasoning_off)


def _remove_the_store_road(session: WorldSession) -> None:
    [road] = [p for p in session.facts().nouns().all_passages() if p.passage_id == PassageId("store_sam")]
    session.aggregates().passages().remove(road)


class TestTurnedBackOnTheWay:
    """移動の途中で道が閉じて戻された人が、本来の到着を待たずに、戻された巡りからまた頼まれることを保証する。"""

    def test_gen_turned_back_by_the_closed_road_is_asked_in_the_next_round_without_doing_anything(self) -> None:
        """ゲンが倉庫 (3 tick 先) へ向かった直後に道が無くなると、2 巡り目にゲンは南の横坑口で頼まれ、そのプロンプトの身体の状態に「いましていること」が出ない。"""
        session = MineVillageSession(round_limit=2).started()
        answers = _StoreRoadClosesAfterGen(session, {_GEN: [_reply("travel_to", "gen_goes", destination="倉庫")]})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        gens = [prompt for person, prompt in answers.prompts if person == _GEN]
        assert len(gens) == 2
        assert "いましていること" not in gens[1]
        location = session.store.session().facts().whereabouts().location_of(PersonBody(_GEN))
        assert location == AtSpot(SpotId("south_adit_mouth"), OpenArea())

    def test_gen_on_the_way_is_doing_the_travel_until_the_arrival_time(self) -> None:
        """道が閉じなければ、倉庫 (3 tick 先) へ向かったゲンの身体の状態は、1 巡り後に「いましていること: 「倉庫」へ向かっている (Day 1 深夜 1:30 ごろまで)」になる。移動を行っている最中に写していたときと同じ文面。"""
        session = MineVillageSession(round_limit=1).started()
        answers = _AnswersByPerson(session, {_GEN: [_reply("travel_to", "gen_goes", destination="倉庫")]})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        design = mine_village_design()
        oneself = Oneself.of(_GEN, session.store.session().facts(), design.action_texts)
        assert oneself.doing_lines(design.surroundings_texts.scene, design.clock_wording, {}) == [
            "  いましていること: 「倉庫」へ向かっている (Day 1 深夜 1:30 ごろまで)"
        ]


class _CountingThinkers(ActionChoosingCompletion):
    """同時に考えている人数の最大を数える。並べて呼ばれたかが分かるよう、少しだけ考える。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thinking = 0
        self.most_at_once = 0

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._lock:
            self._thinking += 1
            self.most_at_once = max(self.most_at_once, self._thinking)
        time.sleep(0.05)
        with self._lock:
            self._thinking -= 1
        return _murmur("murmur")


class TestThinkingAtOnceIsCapped:
    """BeingsTakingTurnsAtOnce が、同時に考えさせる人数を上限 (max_thinking) までに抑えることを保証する。"""

    def test_at_most_two_think_at_once_when_capped_at_two(self) -> None:
        """上限を 2 にすると、4 人にターンがあっても、同時に考えるのは 2 人まで。"""
        session = MineVillageSession(round_limit=1).started()
        completion = _CountingThinkers()
        takers = BeingsTakingTurnsAtOnce(session.turn_steps(completion), max_thinking=2)

        session.play_rounds(takers)(PlayRoundsCommand(WORLD))

        assert completion.most_at_once == 2

    def test_everyone_thinks_at_once_without_a_cap(self) -> None:
        """上限を決めなければ、ターンのある 4 人が同時に考える。"""
        session = MineVillageSession(round_limit=1).started()
        completion = _CountingThinkers()

        session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))

        assert completion.most_at_once == 4


class _SlowAfterTheFirst(ActionChoosingCompletion):
    """1 人目はすぐ答え、2 人目からは少し考える。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._calls = 0

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._lock:
            self._calls += 1
            call = self._calls
        if call > 1:
            time.sleep(0.05)
        return _murmur(f"murmur_{call}")


class _RestFailAfterTheFirstTurn(ActionChoosingCompletion):
    """4 人とも考え始めてから、最初の呼び出しが一言つぶやく。残りの 3 人は、最初の人のターンが終わったあとで、決めた例外で落ちる。"""

    _LONGEST_WAIT_SECONDS = 5.0

    def __init__(self, error: Exception) -> None:
        self._error = error
        self._lock = threading.Lock()
        self._calls = 0
        # 考え始める前の呼び出しは取り消されて理由を残さないので、全員が考え始めるまで誰も答えない
        self._everyone_is_thinking = threading.Barrier(4)
        self.first_turn_has_finished = threading.Event()

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._lock:
            self._calls += 1
            call = self._calls
        self._everyone_is_thinking.wait(self._LONGEST_WAIT_SECONDS)
        if call == 1:
            return _murmur("murmur_1")
        assert self.first_turn_has_finished.wait(self._LONGEST_WAIT_SECONDS), "the first turn did not finish"
        raise self._error


def _play_ending_after_the_first_turn(error: Exception) -> PlayStopped:
    session = MineVillageSession(round_limit=1).started()
    completion = _RestFailAfterTheFirstTurn(error)

    def ended_after_the_first(command: WorldHasEndedCommand) -> bool:
        if not _finished_turns(session):
            return False
        completion.first_turn_has_finished.set()
        return True

    takers = BeingsTakingTurnsAtOnce(session.turn_steps(completion))
    return session.play_rounds(takers, world_has_ended=cast(WorldHasEnded, ended_after_the_first))(
        PlayRoundsCommand(WORLD)
    )


class TestLettingGoWhileCallsFail:
    """世界が終わって考え中の選択を捨てるとき、LLM の呼び出しの失敗だけを捨てた選択に残し、ほかの例外は隠さずに上げることを保証する。"""

    def test_failed_llm_calls_are_kept_as_the_reasons_of_the_discarded_choices(self) -> None:
        """最初の人のターンのあとで世界が終わり、考え中の 3 人の呼び出しが LLM の呼び出しの失敗で落ちると、3 人の捨てた選択にその文が残る。"""
        stopped = _play_ending_after_the_first_turn(
            ActionChoosingCallFailed("LlmApiCallException: no reply in 95 seconds")
        )

        assert [str(d.failure) for d in stopped.discarded] == ["LlmApiCallException: no reply in 95 seconds"] * 3

    def test_exception_other_than_a_failed_llm_call_is_raised_while_letting_go(self) -> None:
        """最初の人のターンのあとで世界が終わり、考え中の呼び出しが LLM の呼び出しの失敗でない例外 (KeyError) で落ちると、捨てた選択に紛れさせず、遊びの外まで上がる。"""
        with pytest.raises(KeyError):
            _play_ending_after_the_first_turn(KeyError("tool_call_id"))


class TestLettingGoUnderTheCap:
    """上限より多くの人にターンがあるとき、巡りの途中で世界が終わると、まだ始めていない呼び出しを取り消すことを保証する。"""

    def test_calls_not_started_are_discarded_without_an_exchange(self) -> None:
        """上限 1 で 4 人にターンがあり、最初の人のターンのあとで世界が終わると、残りの 3 人の選択は捨てられ、始めていなかった呼び出しはやりとりを持たない。"""
        session = MineVillageSession(round_limit=1).started()
        takers = BeingsTakingTurnsAtOnce(
            session.turn_steps(_SlowAfterTheFirst()),
            max_thinking=1,
        )
        # 1 人目のターンを終えたところで、世界が終わったと答える
        ended_after_the_first = cast(
            WorldHasEnded,
            lambda command: any(isinstance(e, TurnFinishedEvent) for e in session.turn_round_events),
        )

        stopped = session.play_rounds(takers, world_has_ended=ended_after_the_first)(PlayRoundsCommand(WORLD))

        assert isinstance(stopped.reason, WorldEnded)
        assert len(stopped.discarded) == 3
        assert any(d.exchange is None and d.failure is None for d in stopped.discarded)

    def test_cap_below_one_is_refused(self) -> None:
        """同時に考えさせる人数の上限に 0 を渡すと ValueError で断る。"""
        session = MineVillageSession(round_limit=1).started()

        with pytest.raises(ValueError):
            BeingsTakingTurnsAtOnce(
                session.turn_steps(_CountingThinkers()),
                max_thinking=0,
            )


class TestCurrentObjective:
    """人ごとの目的 (objective) を書かなかった人には、【現在の目的】の節を出さないことを保証する。"""

    def test_person_without_objective_gets_no_current_objective_section(self) -> None:
        """ゲンの目的を省くと、ゲンのシステムプロンプトに【現在の目的】が無く、目的のあるサヨには自分の目的が出る。"""
        session = MineVillageSession(round_limit=1, without_objective=("gen",)).started()
        answers = _AnswersByPerson(session, {})

        session.play_rounds(session.beings_taking_turns(answers))(PlayRoundsCommand(WORLD))

        systems = dict(answers.systems)
        assert "【現在の目的】" not in systems[_GEN].splitlines()
        assert "【現在の目的】" in systems[PersonId("sayo")].splitlines()
        assert "ゲンと二人そろって、坑道の奥の昇降機で外へ出る。" in systems[PersonId("sayo")]


class TestClosingComesFromTheWorld:
    """ターンの締めの一文と【直近の出来事】の前置きを、世界 (ja_default.yaml の working_memory_texts) が渡すことを保証する。"""

    def test_prompt_ends_with_the_old_runs_closing(self) -> None:
        """廃坑の山村 v2 でゲンに渡るプロンプトは、古い run と同じ「利用可能なツールから、次に取るべき 1 つの行動だけを選んでください。」で終わる。"""
        session = MineVillageSession(round_limit=1).started()
        completion = ScriptedActionChoosing(_murmuring(4))

        session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))

        assert (
            completion.calls[0]
            .messages[-1]["content"]
            .rstrip()
            .endswith("利用可能なツールから、次に取るべき 1 つの行動だけを選んでください。")
        )

    def test_recent_events_begin_with_the_new_worlds_preamble(self) -> None:
        """廃坑の山村 v2 でゲンに渡るプロンプトの【直近の出来事】は「観測（世界から届いた事象）と、あなた自身の行動が時系列に並ぶ。」で始まり、「行動の結果」とは書かない。"""
        session = MineVillageSession(round_limit=1).started()
        completion = ScriptedActionChoosing(_murmuring(4))

        session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))

        content = completion.calls[0].messages[-1]["content"]
        assert "【直近の出来事】\n観測（世界から届いた事象）と、あなた自身の行動が時系列に並ぶ。\n" in content
        assert "行動の結果" not in content


_REFUSED_FOR_PAYMENT = "LlmApiCallException: LLM API call failed: 402 Payment Required"
_SAYO_SPEAKS = _reply("speak", "sayo_speaks", reach="ふつうの声で話す", content="灯りを点けよう")
_SAYOS_WORDS = "サヨが「灯りを点けよう」と言った。"


def _interrupt_and_resume(session: MineVillageSession) -> None:
    rounds = session.turn_rounds.get(WORLD)
    rounds.stop(RoundsStoppedAs.INTERRUPTED)
    rounds.resume(RoundCount(1))
    session.turn_rounds.save(rounds)


def _gens_perceptions(session: MineVillageSession, body: str) -> int:
    return sum(
        1
        for e in session.short_term_memories.get(BeingId(_GEN.value)).unsummarized()
        if isinstance(e, Perception) and e.observation.body == body
    )


class TestStoppingOnPaymentRefusalWhileThinkingAtOnce:
    """並べて考える 4 人のうちゲンが支払いを理由に断られたとき、ゲンの手番だけを残して止まり、続きでその手番から回ることを保証する (D2761)。"""

    def _refused_while_sayo_speaks(self) -> tuple[MineVillageSession, PlayStopped, WorldTick]:
        session = MineVillageSession(round_limit=1, delivers_world_events=True).started()
        before = session.scope.run(lambda world: world.clock().now())
        completion = _ThinkingAtOnce(
            {
                _SAYO: [_Planned(_SAYO_SPEAKS)],
                _GEN: [
                    _Planned(
                        ActionChoosingRefusedForPayment(_REFUSED_FOR_PAYMENT),
                        returns_after=_has_finished(session, _SAYO),
                    )
                ],
            }
        )
        stopped = session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))
        assert completion.timed_out == []
        return session, stopped, before

    def test_refused_turn_stops_the_play_and_the_others_act(self) -> None:
        """ゲンが断られると、ほかの 3 人の手は確定し、ゲンには手番を終えた記録も試みも無く、時間を進めずに ChoosingRefusedForPayment で止まる。"""
        session, stopped, before = self._refused_while_sayo_speaks()

        assert stopped == PlayStopped(ChoosingRefusedForPayment((_REFUSED_FOR_PAYMENT,)))
        assert {e.person for e in _finished_turns(session)} == {_HARU, _SAYO, _MIO}
        assert _answered_attempts(session, _GEN) == []
        assert session.scope.run(lambda world: world.clock().now()) == before
        assert session.turn_rounds.get(WORLD).due_turns() == (_GEN,)

    def test_what_gen_perceived_while_refused_reaches_him_once(self) -> None:
        """ゲンが考えているあいだに確定したサヨの言葉は、断られたあとでゲンの短期記憶に 1 回だけ入る。"""
        session, _, _ = self._refused_while_sayo_speaks()

        assert _gens_perceptions(session, _SAYOS_WORDS) == 1

    def test_resumed_play_asks_only_gen_and_he_sees_what_the_others_did_once(self) -> None:
        """止まった遊びを続けると、その巡りではゲンだけに頼み、ゲンのプロンプトにはサヨの言葉が 1 回だけ出る。ほかの人は同じ巡りで 2 回目の手番をもらわない。"""
        session, _, before = self._refused_while_sayo_speaks()
        _interrupt_and_resume(session)
        completion = _ThinkingAtOnce({})

        stopped = session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))

        assert stopped == PlayStopped(RoundLimitReached())
        assert completion.asked == [_GEN]
        [(_, gens_prompt)] = completion.prompts
        assert gens_prompt.count(_SAYOS_WORDS) == 1
        assert _gens_perceptions(session, _SAYOS_WORDS) == 1
        assert [e.person for e in _finished_turns(session)].count(_SAYO) == 1
        assert session.scope.run(lambda world: world.clock().now()).value - before.value == 1

    def test_refused_again_after_resuming_changes_nothing(self) -> None:
        """続けてもゲンがまた断られると、時間を進めずにすぐ止まり、3 回繰り返してもゲンの手番は残ったまま、サヨの言葉も 1 回しか入らない。"""
        session, _, before = self._refused_while_sayo_speaks()

        for _ in range(3):
            _interrupt_and_resume(session)
            completion = _ThinkingAtOnce({_GEN: [_Planned(ActionChoosingRefusedForPayment(_REFUSED_FOR_PAYMENT))]})
            stopped = session.play_rounds(session.beings_taking_turns_at_once(completion))(PlayRoundsCommand(WORLD))
            assert (stopped, completion.asked) == (
                PlayStopped(ChoosingRefusedForPayment((_REFUSED_FOR_PAYMENT,))),
                [_GEN],
            )

        assert session.scope.run(lambda world: world.clock().now()) == before
        assert session.turn_rounds.get(WORLD).due_turns() == (_GEN,)
        assert {e.person for e in _finished_turns(session)} == {_HARU, _SAYO, _MIO}
        assert _gens_perceptions(session, _SAYOS_WORDS) == 1

    def test_refused_turn_one_by_one_also_keeps_the_turn(self) -> None:
        """1 人ずつ回すときもゲンの手番だけが残り、ほかの 3 人には頼んで手を確定させる。"""
        session = MineVillageSession(round_limit=1).started()
        completion = _ThinkingAtOnce({_GEN: [_Planned(ActionChoosingRefusedForPayment(_REFUSED_FOR_PAYMENT))]})

        stopped = session.play_rounds(session.beings_taking_turns(completion))(PlayRoundsCommand(WORLD))

        assert stopped == PlayStopped(ChoosingRefusedForPayment((_REFUSED_FOR_PAYMENT,)))
        assert {e.person for e in _finished_turns(session)} == {_HARU, _SAYO, _MIO}
        assert session.turn_rounds.get(WORLD).due_turns() == (_GEN,)
        assert sorted(p.value for p in completion.asked) == ["gen", "haru", "mio", "sayo"]
