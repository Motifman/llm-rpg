"""会議と自由時間の状態 (GamePhaseState) が、辻褄の合わない tick では作れないことを保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.domain.world_graph.enum.game_phase import GamePhase
from ai_rpg_world.domain.world_graph.exception.spot_graph_exception import (
    GamePhaseTransitionException,
)
from ai_rpg_world.domain.world_graph.value_object.game_phase_state import (
    GamePhaseState,
)


class TestStateValidation:
    """状態そのものの不整合は構築時に弾く。"""

    def test_negative_tick_is_rejected(self) -> None:
        """負の tick はありえない。"""
        with pytest.raises(GamePhaseTransitionException):
            GamePhaseState(
                phase=GamePhase.FREE_ROAM,
                started_at_tick=-1,
                last_activity_tick=-1,
            )

    def test_activity_before_start_is_rejected(self) -> None:
        """最終活動が開始より前にはなりえない。

        ここが崩れると沈黙の経過が負になり、会議が永久に終わらない。
        """
        with pytest.raises(GamePhaseTransitionException):
            GamePhaseState(
                phase=GamePhase.MEETING,
                started_at_tick=10,
                last_activity_tick=5,
            )
