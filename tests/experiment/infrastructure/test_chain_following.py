from __future__ import annotations

from typing import Any

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.experiment.infrastructure.chain_following import (
    ActionChain,
    ArrivedAt,
    ChainFollowing,
    ChainStep,
    Holding,
    WayFinding,
)
from ai_rpg_world.experiment.infrastructure.random_action_choosing import CandidateTable

_SYSTEM = """【この場所の造り】
  広場 (昼は明るい) → 井戸 まで 30 分 / 倉庫 まで 30 分
  井戸 (昼は明るい) → 広場 まで 30 分 / 事務所 まで 30 分
  倉庫 (明るい) → 広場 まで 30 分 / 事務所 まで 90 分
  事務所 (明るい) → 井戸 まで 30 分 / 倉庫 まで 90 分

【ペルソナ】
あなたはハル、測量士。
"""

_OTHER_SYSTEM = _SYSTEM.replace("あなたはハル、", "あなたはミオ、")


def _scene(here: str, *ways: tuple[str, str], items: tuple[str, ...] = ()) -> str:
    lines = ["【現在地と周囲】", f"現在地: {here}", "接続先:"]
    lines += [f'  - "{here}と{to}の道" → "{to}"（{state}）' for to, state in ways]
    lines.append("所持アイテム:")
    lines += [f'  - "{item}" — 説明。' for item in items]
    lines += [
        "身体の状態:",
        "  HP: 良好（100/100）",
        "",
        "【直近の出来事】",
        "- [行動] 「昇降機の起動鍵」を落とした",
        '  呼び出し: drop_item(item="昇降機の起動鍵")',
    ]
    return "\n".join(lines)


_AT_SQUARE = _scene("広場", ("井戸", "通行可"), ("倉庫", "通行可"))


class _Inner(ActionChoosingCompletion):
    def __init__(self) -> None:
        self.asked = 0

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        self.asked += 1
        return ActionChoosingReply(tool_call=ToolCallReply(tool_name="inner", arguments={}, call_id="inner"))


def _following(chain: ActionChain, clock: list[int] | None = None) -> tuple[ChainFollowing, _Inner]:
    inner = _Inner()
    now = clock if clock is not None else [0]
    return ChainFollowing(inner, chain, lambda: now[0]), inner


def _choose(
    following: ChainFollowing,
    user: str,
    system: str = _SYSTEM,
    tools: tuple[str, ...] = ("travel_to", "interact", "wait"),
) -> tuple[str, dict[str, Any]]:
    offered = [{"type": "function", "function": {"name": name}} for name in tools]
    reply = following.choose_action(
        [{"role": "system", "content": system}, {"role": "user", "content": user}], offered, reasoning_off=True
    )
    assert reply.tool_call is not None
    return reply.tool_call.tool_name, dict(reply.tool_call.arguments)


def _chain(*steps: ChainStep, from_round: int = 0) -> ActionChain:
    return ActionChain(persona="あなたはハル、", from_round=from_round, steps=steps)


class TestWayFinding:
    """WayFinding.next_place が、プロンプトに見える造りと（通行可）の行き先だけから、目的地へ向かう隣の場所を選ぶことを保証する。"""

    def test_goal_two_places_away_is_reached_through_the_shorter_way(self) -> None:
        """広場から事務所へは、井戸を通れば 2 区間、倉庫を通っても 2 区間なので、造りに先に書かれた井戸を選ぶ。"""
        assert WayFinding().next_place(_SYSTEM, CandidateTable.read(_AT_SQUARE), "事務所") == "井戸"

    def test_a_way_not_open_here_is_avoided(self) -> None:
        """広場から井戸への道が（通行可）でないと、事務所へは倉庫を回る。"""
        table = CandidateTable.read(_scene("広場", ("井戸", "水に浸かっている"), ("倉庫", "通行可")))

        assert WayFinding().next_place(_SYSTEM, table, "事務所") == "倉庫"

    def test_a_way_seen_closed_elsewhere_is_avoided_until_seen_open(self) -> None:
        """井戸で事務所への道が塞がっているのを見たあと、広場からは倉庫を回る。井戸で道が通れると見直すと、また井戸を通る。"""
        finding = WayFinding()
        finding.next_place(
            _SYSTEM, CandidateTable.read(_scene("井戸", ("広場", "通行可"), ("事務所", "崩れている"))), "広場"
        )
        around = finding.next_place(_SYSTEM, CandidateTable.read(_AT_SQUARE), "事務所")
        finding.next_place(
            _SYSTEM, CandidateTable.read(_scene("井戸", ("広場", "通行可"), ("事務所", "通行可"))), "広場"
        )

        assert (around, finding.next_place(_SYSTEM, CandidateTable.read(_AT_SQUARE), "事務所")) == ("倉庫", "井戸")

    def test_ways_seen_closed_elsewhere_are_looked_at_again_when_no_way_is_left(self) -> None:
        """井戸からも倉庫からも事務所への道が塞がっていたと見たあと、広場から事務所への道が無くなるので、ほかの場所で見た塞がりを忘れて井戸を通る。"""
        finding = WayFinding()
        for at, back in (("井戸", "広場"), ("倉庫", "広場")):
            finding.next_place(
                _SYSTEM, CandidateTable.read(_scene(at, (back, "通行可"), ("事務所", "崩れている"))), back
            )

        assert finding.next_place(_SYSTEM, CandidateTable.read(_AT_SQUARE), "事務所") == "井戸"

    def test_a_neighbour_goal_is_chosen_as_it_is(self) -> None:
        """目的地が（通行可）の隣なら、その場所を選ぶ。"""
        assert WayFinding().next_place(_SYSTEM, CandidateTable.read(_AT_SQUARE), "倉庫") == "倉庫"


class TestChainFollowing:
    """ChainFollowing が、手順の人だけに手順をたどらせ、ほかの人の行動は中の選び手に任せることを保証する。"""

    def test_other_people_are_left_to_the_inner_choosing(self) -> None:
        """system の文に手順の人の名乗りが無い人の行動は、中の選び手が選ぶ。"""
        following, inner = _following(_chain(ChainStep("interact", {"target": "金庫"})))

        assert (_choose(following, _AT_SQUARE, _OTHER_SYSTEM)[0], inner.asked) == ("inner", 1)

    def test_the_chain_waits_before_its_round(self) -> None:
        """巡りが from_round に届く前は、手順の人は待つ。届いたら最初の手順を選ぶ。"""
        clock = [39]
        following, _ = _following(_chain(ChainStep("interact", {"target": "金庫"}), from_round=40), clock)
        before = _choose(following, _AT_SQUARE)[0]
        clock[0] = 40

        assert (before, _choose(following, _AT_SQUARE)[0]) == ("wait", "interact")

    def test_before_its_round_without_wait_offered_the_inner_choosing_chooses(self) -> None:
        """巡りが from_round に届く前に wait が候補に無いと、手順を始めず、中の選び手が選ぶ。"""
        following, inner = _following(_chain(ChainStep("interact", {"target": "金庫"}), from_round=40), [39])

        assert (_choose(following, _AT_SQUARE, tools=("interact",))[0], inner.asked) == ("inner", 1)

    def test_a_step_whose_tool_is_not_offered_waits_without_moving_on(self) -> None:
        """手順の道具が候補に無い手番は、待って、手順を進めない。道具が候補に戻ると、その手順を選ぶ。"""
        following, _ = _following(_chain(ChainStep("interact", {"target": "発電機"}), ChainStep("wait", {})))

        not_offered = _choose(following, _AT_SQUARE, tools=("travel_to", "wait"))[0]

        assert (not_offered, _choose(following, _AT_SQUARE)[0]) == ("wait", "interact")

    def test_travel_steps_head_for_the_next_place_until_arrived(self) -> None:
        """行き先が事務所の手順は、着くまで隣の場所を選んで進み、事務所に着いたら次の手順へ移る。"""
        following, _ = _following(
            _chain(
                ChainStep("travel_to", {"destination": "事務所"}, ArrivedAt("事務所")),
                ChainStep("interact", {"target": "金庫"}),
            )
        )

        first = _choose(following, _AT_SQUARE)
        arrived = _choose(following, _scene("事務所", ("井戸", "通行可")))

        assert (first, arrived[0]) == (
            ("travel_to", {"destination": "井戸", "inner_thought": "決めた手順をたどる"}),
            "interact",
        )

    def test_a_holding_step_repeats_until_the_item_is_in_the_belongings(self) -> None:
        """「起動鍵を持つまで」の手順は、所持アイテムに起動鍵が出るまで同じ操作を選ぶ。直近の出来事の呼び出しの行に名前が出ても済んだとしない。"""
        following, _ = _following(
            _chain(
                ChainStep("interact", {"target": "金庫"}, Holding("昇降機の起動鍵")),
                ChainStep("wait", {}),
            )
        )
        again = _choose(following, _AT_SQUARE)[0]
        twice = _choose(following, _AT_SQUARE)[0]
        held = _choose(following, _scene("広場", ("井戸", "通行可"), items=("昇降機の起動鍵",)))[0]

        assert (again, twice, held) == ("interact", "interact", "wait")

    def test_a_step_without_a_condition_is_chosen_once(self) -> None:
        """済んだと見る条件の無い手順は、1 度選んだら次の手順へ移る。"""
        following, _ = _following(_chain(ChainStep("interact", {"target": "灯"}), ChainStep("wait", {})))

        assert [_choose(following, _AT_SQUARE)[0] for _ in range(2)] == ["interact", "wait"]

    def test_the_last_step_is_repeated_once_every_step_is_done(self) -> None:
        """最後の手順まで済むと、そのあとは最後の手順を選び続ける。"""
        following, _ = _following(_chain(ChainStep("wait", {}), ChainStep("interact", {"target": "操作盤"})))

        assert [_choose(following, _AT_SQUARE)[0] for _ in range(4)] == ["wait", "interact", "interact", "interact"]
