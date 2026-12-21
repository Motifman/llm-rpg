"""食料劣化stageが、確定区間が未配線のときに、依存先へ触れる前に実行を断ることを保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.application.world_graph.food_spoilage_stage_service import (
    FoodSpoilageStageService,
)
from ai_rpg_world.domain.common.value_object import WorldTick
from ai_rpg_world.domain.item.value_object.item_spec_id import ItemSpecId

SPEC_ID = ItemSpecId.create(101)


def test_missing_scope_rejects_before_legacy_repository_access() -> None:
    """旧repository・callbackを保持せず、腐敗対象があれば未配線を拒否する。"""
    stage = FoodSpoilageStageService(
        spoilable_specs={SPEC_ID: 4},
    )

    assert not hasattr(stage, "_item_repository")
    assert not hasattr(stage, "_spoiled_callback")
    assert not hasattr(stage, "_spoiled_batch_callback")

    with pytest.raises(RuntimeError, match="CommandScopeFactory"):
        stage.run(WorldTick(4))
