"""状態異常stageが、確定区間が未配線のときに、依存先へ触れる前に実行を断ることを保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.application.world_graph.status_effects_tick_stage_service import (
    StatusEffectsTickStageService,
)
from ai_rpg_world.domain.common.value_object import WorldTick


class TestStatusEffectsTickCommandScope:
    """状態異常stageが、旧来の依存を持たず、確定区間なしでは動かないことを保証する。"""

    def test_missing_scope_rejects_without_legacy_dependencies(self) -> None:
        """旧repository・publisherを保持せず、scope未配線なら実行を拒否する。"""
        stage = StatusEffectsTickStageService()

        assert not hasattr(stage, "_player_status_repository")
        assert not hasattr(stage, "_event_publisher")

        with pytest.raises(RuntimeError, match="CommandScopeFactory"):
            stage.run(WorldTick(1))
