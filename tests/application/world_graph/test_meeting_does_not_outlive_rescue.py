"""会議が救命の猶予を食い潰さないことを保証する。

#864 のマージ後レビューで見つかった穴。倒れている相手を報告すると、
**その相手がちょうど死ぬ**状態だった。

    grace_ticks        = 30   (倒れてから 30 tick で DEAD 確定)
    MEETING_TICK_LIMIT = 30   (会議は最大 30 tick)

report_body は「倒れているが蘇生できる相手」を見つけたときの手段で、
全員が死体の場所に集まる。ところが会議中は tend_to_player が露出しない
ので、隣に居るのに手当てできない。会議が上限まで走ると猶予と一致して、
**報告した行為そのものが相手を死体に変える**。

これは #848 で置いた判断と衝突する。

> 倒れている (is_down) だけの相手は蘇生できるので生存として数えます。
> ここで終わらせると、駆けつけて助け起こす行為の意味が消えます。

2 つの数字が一致していたのは偶然で、突き合わせた形跡が無かった。会議中に
tend_to_player を出すのは症状の緩和にすぎない (誰も手当てを選ばなければ
同じことが起きる)。**本体は 2 つの時間の関係を構造で固定すること**。
"""

from __future__ import annotations

from ai_rpg_world.application.llm.tool_exposure import PHASE_COMMON_TOOLS
from ai_rpg_world.application.player.services.player_death_grace_tick_stage import (
    PlayerDeathGraceTickStage,
)
from ai_rpg_world.application.world_graph.game_phase_store import GamePhaseStore


class TestMeetingEndsBeforeTheGraceExpires:
    """会議の上限は、倒れた人が死ぬまでの猶予より必ず短い。"""

    def test_the_meeting_limit_is_shorter_than_the_death_grace(self) -> None:
        """会議は救命猶予より先に終わる。

        ここが逆転すると、会議に巻き込まれている間に倒れている人が死ぬ。
        どちらの定数を後から動かしても、この関係が壊れた時点で落ちる。
        """
        assert GamePhaseStore.DEFAULT_MEETING_TICK_LIMIT < PlayerDeathGraceTickStage.DEFAULT_GRACE_TICKS

    def test_there_is_room_to_reach_the_fallen_afterwards(self) -> None:
        """会議が終わってから駆けつける余地が残る。

        1 tick でも短ければ上の条件は満たすが、閉じた瞬間に死ぬのでは
        「助けに行く」が選べない。移動と手当てに要る分を残す。
        """
        remaining = PlayerDeathGraceTickStage.DEFAULT_GRACE_TICKS - GamePhaseStore.DEFAULT_MEETING_TICK_LIMIT

        assert remaining >= 5


class TestTendingIsAvailableDuringMeetings:
    """会議中も倒れている人に手当てできる。"""

    def test_tend_to_player_is_a_phase_common_tool(self) -> None:
        """tend_to_player はフェーズを問わず出る。

        全員が死体の場所に集まっているのに手当てだけできない、という
        状態を作らない。露出が無闇に広がる心配は無い。#860 の行ゲートが
        「同席かつ行動不能な相手が居るときだけ」に絞っている。

        蘇生の無い世界は、engine ではなくシナリオが `disabled_tools` で
        落とす。ここから外すと、蘇生のある世界を壊す。
        """
        assert "tend_to_player" in PHASE_COMMON_TOOLS
