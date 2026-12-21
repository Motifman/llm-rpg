from __future__ import annotations

import pytest

from ai_rpg_world.being.application.receive_action_taken import ReceiveActionTaken, ReceiveActionTakenCommand
from ai_rpg_world.being.application.recent_events_text import recent_events_text
from ai_rpg_world.being.contract import (
    UNKNOWN,
    ActionTaken,
    AgentMove,
    Observation,
    ObservedTime,
    OccurrenceOrder,
    OwnAction,
    PersonInText,
    SeenOrHeard,
    TextWithPeople,
)
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.infrastructure.in_memory_memory_turn_clock import InMemoryMemoryTurnClock
from ai_rpg_world.being.infrastructure.in_memory_short_term_memory_repository import (
    InMemoryShortTermMemoryRepository,
)
from tests.support.being_scope import in_memory_being_scope

GEN = BeingId("gen")
SAYO = PersonInText(handle=2, appearance="髪を結った娘", visible_name="サヨ")
_TIME = ObservedTime(display="1 日目 06:00")
_ORDER = OccurrenceOrder(environment="廃坑の山村", value=3.0)


def _observation(body: str | TextWithPeople, route: object = OwnAction()) -> Observation:
    return Observation(
        body=body,
        route=route,
        time=_TIME,
        subject_is_self=True,
        subject_name=UNKNOWN,
        source=UNKNOWN,
        place=UNKNOWN,
        addressed_to_self=True,
        order=_ORDER,
    )


def _choosing(memories: InMemoryShortTermMemoryRepository, clock: InMemoryMemoryTurnClock) -> None:
    memory = memories.get(GEN)
    memory.act(AgentMove(call_id="call_1", tool_name="give_item", arguments={}), current_turn=1)
    memories.save(memory)
    clock.advance_turn(GEN)


class TestReceiveActionTaken:
    """ReceiveActionTaken が、行動の返事と、その行為について本人が知った観測を、受け取ったときの呼び名で短期記憶に残すことを保証する。"""

    def test_people_in_the_summary_and_the_noticed_are_named_as_seen_when_received(self) -> None:
        """ゲンがサヨに鍵を渡そうとして断られると、要約も断りの観測も「サヨ」の呼び名で残り、行動のすぐ後に断りが並ぶ。"""
        memories = InMemoryShortTermMemoryRepository()
        clock = InMemoryMemoryTurnClock()
        _choosing(memories, clock)
        taken = ActionTaken(
            call_id="call_1",
            action_summary=TextWithPeople(template="「{target}」に「鍵」を渡そうとした", people={"target": SAYO}),
            accepted=False,
            time=_TIME,
            order=_ORDER,
        )
        noticed = _observation(TextWithPeople(template="{target}は手がふさがっている", people={"target": SAYO}))

        ReceiveActionTaken(in_memory_being_scope(short_term_memories=memories, memory_turns=clock)).execute(
            ReceiveActionTakenCommand(GEN, taken, noticed)
        )

        assert recent_events_text(memories.get(GEN)) == (
            "- [1 日目 06:00] [行動] 「サヨ」に「鍵」を渡そうとした\n- [1 日目 06:00] サヨは手がふさがっている"
        )

    def test_without_anything_noticed_only_the_action_is_kept(self) -> None:
        """本人が知ったことが無ければ、行動の行だけが残る。"""
        memories = InMemoryShortTermMemoryRepository()
        clock = InMemoryMemoryTurnClock()
        _choosing(memories, clock)
        taken = ActionTaken(call_id="call_1", action_summary="待った", accepted=True, time=_TIME, order=_ORDER)

        ReceiveActionTaken(in_memory_being_scope(short_term_memories=memories, memory_turns=clock)).execute(
            ReceiveActionTakenCommand(GEN, taken)
        )

        assert recent_events_text(memories.get(GEN)) == "- [1 日目 06:00] [行動] 待った"

    def test_a_warning_is_kept_between_the_action_and_what_was_noticed(self) -> None:
        """使わなかった引数の警告を受け取ると、行動の行のすぐ後、行為について知ったことの前に、警告の行が並ぶ。"""
        memories = InMemoryShortTermMemoryRepository()
        clock = InMemoryMemoryTurnClock()
        _choosing(memories, clock)
        taken = ActionTaken(
            call_id="call_1",
            action_summary=TextWithPeople(template="「{target}」に対して荷から何かを抜き取る", people={"target": SAYO}),
            accepted=True,
            time=_TIME,
            order=_ORDER,
        )
        warning = _observation("「操作する」の「荷から何かを抜き取る」では「item」を指定できないので、使わなかった。")

        ReceiveActionTaken(in_memory_being_scope(short_term_memories=memories, memory_turns=clock)).execute(
            ReceiveActionTakenCommand(GEN, taken, _observation("相手の荷から何かを抜き取った。"), (warning,))
        )

        assert recent_events_text(memories.get(GEN)) == (
            "- [1 日目 06:00] [行動] 「サヨ」に対して荷から何かを抜き取る\n"
            "- [1 日目 06:00] 「操作する」の「荷から何かを抜き取る」では「item」を指定できないので、使わなかった。\n"
            "- [1 日目 06:00] 相手の荷から何かを抜き取った。"
        )

    def test_words_said_while_acting_are_kept_just_before_the_action(self) -> None:
        """行動しながら言った一言を渡すと、断られた行動でも、同じターンの行動の行のすぐ前に、環境が書いた文のまま残る (#2694)。"""
        memories = InMemoryShortTermMemoryRepository()
        clock = InMemoryMemoryTurnClock()
        _choosing(memories, clock)
        taken = ActionTaken(
            call_id="call_1", action_summary="金庫を開けようとした", accepted=False, time=_TIME, order=_ORDER
        )

        ReceiveActionTaken(in_memory_being_scope(short_term_memories=memories, memory_turns=clock)).execute(
            ReceiveActionTakenCommand(
                GEN,
                taken,
                _observation("番号が違った。"),
                (_observation("使わなかった。"),),
                (_observation("あなたは言った: 「開くかな」"),),
            )
        )

        assert recent_events_text(memories.get(GEN)) == (
            "- [1 日目 06:00] あなたは言った: 「開くかな」\n"
            "- [1 日目 06:00] [行動] 金庫を開けようとした\n"
            "- [1 日目 06:00] 使わなかった。\n"
            "- [1 日目 06:00] 番号が違った。"
        )

    def test_words_through_another_route_are_rejected(self) -> None:
        """自分が言った一言を OwnAction 以外の経路で渡すと、コマンドを作る時点で ValueError を投げる。"""
        taken = ActionTaken(call_id="call_1", action_summary="待った", accepted=True, time=_TIME)

        with pytest.raises(ValueError, match="OwnAction"):
            ReceiveActionTakenCommand(GEN, taken, said=(_observation("鐘が鳴った", route=SeenOrHeard()),))

    def test_a_warning_through_another_route_is_rejected(self) -> None:
        """警告を OwnAction 以外の経路で渡すと、コマンドを作る時点で ValueError を投げる。"""
        taken = ActionTaken(call_id="call_1", action_summary="待った", accepted=True, time=_TIME)

        with pytest.raises(ValueError, match="OwnAction"):
            ReceiveActionTakenCommand(GEN, taken, None, (_observation("鐘が鳴った", route=SeenOrHeard()),))

    def test_noticed_through_another_route_is_rejected(self) -> None:
        """本人が知ったことを OwnAction 以外の経路で渡すと、コマンドを作る時点で ValueError を投げる。"""
        taken = ActionTaken(call_id="call_1", action_summary="待った", accepted=True, time=_TIME)

        with pytest.raises(ValueError, match="OwnAction"):
            ReceiveActionTakenCommand(GEN, taken, _observation("鐘が鳴った", route=SeenOrHeard()))
