"""会議中も、倒れている人を手当てできることを保証する。"""

from __future__ import annotations

from ai_rpg_world.application.llm.tool_exposure import PHASE_COMMON_TOOLS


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
