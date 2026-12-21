"""death graceをplayer単位で確定し、退場状態と通知を分離する。"""

from unittest.mock import Mock

import pytest

from ai_rpg_world.application.player.services.player_death_grace_tick_stage import (
    PlayerDeathGraceTickStage,
)
from ai_rpg_world.application.player.services.player_death_grace_timer import (
    PlayerDeathGraceTimer,
)
from ai_rpg_world.domain.common.value_object import WorldTick
from ai_rpg_world.domain.player.service.player_outcome_registry import (
    PlayerOutcomeRegistry,
)
from ai_rpg_world.domain.player.value_object.player_id import PlayerId


def test_missing_scope_rejects_before_reading_the_timer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """確定区間未配線なら期限超過候補を読む前にstageを拒否する。"""
    timer = PlayerDeathGraceTimer()
    overdue_players = Mock(side_effect=AssertionError("未配線時にtimerを読んではならない"))
    monkeypatch.setattr(timer, "overdue_players", overdue_players)
    stage = PlayerDeathGraceTickStage(
        outcome_registry=PlayerOutcomeRegistry.new_for_players([PlayerId(1)]),
        grace_timer=timer,
        grace_ticks=30,
    )

    with pytest.raises(RuntimeError, match="CommandScopeFactoryが未配線"):
        stage.run(WorldTick(30))

    overdue_players.assert_not_called()
