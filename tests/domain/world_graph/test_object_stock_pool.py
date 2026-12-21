"""備蓄プール (stock pool) の内部の key が、SpotObject の visible_state に出ないことを保証する。"""

from __future__ import annotations

from ai_rpg_world.domain.world.enum.world_enum import ObjectTypeEnum
from ai_rpg_world.domain.world_graph.entity.spot_object import SpotObject
from ai_rpg_world.domain.world_graph.value_object.interaction_def import (
    InteractionDef,
)
from ai_rpg_world.domain.world_graph.value_object.spot_object_id import SpotObjectId

OBJ_ID = SpotObjectId.create(1)


def _pool_object(*, interactions: tuple[InteractionDef, ...] = (), **state) -> SpotObject:
    base = {
        "stock": 6,
        "stock_capacity": 6,
        "stock_tick": 0,
        "stock_refill_interval": 8,
    }
    base.update(state)
    return SpotObject(
        object_id=OBJ_ID,
        name="貝の岩棚",
        description="t",
        object_type=ObjectTypeEnum.RESOURCE,
        state=base,
        interactions=interactions,
    )


class TestStockKeysHiddenFromPrompt:
    """備蓄プールの内部 bookkeeping key は visible_state から除外される。"""

    def test_stock_pool_keys_not_in_visible_state(self) -> None:
        """stock / stock_capacity / stock_tick / stock_refill_interval は
        第三者プロンプト用 visible_state に出さない (生の内部値が漏れると
        `stock=0` のような未整形値が見え、lazy 未計算で矛盾する)。"""
        obj = _pool_object(stock=12, stock_capacity=12, stock_tick=0, stock_refill_interval=6)
        vis = obj.visible_state()
        for k in ("stock", "stock_capacity", "stock_tick", "stock_refill_interval"):
            assert k not in vis

    def test_stock_key_hidden_generically_other_state_visible(self) -> None:
        """stock 系 key は pool 以外の object でも汎用除外され、それ以外の
        state (opened 等) は従来どおり visible_state に残る。"""
        obj = SpotObject(
            object_id=OBJ_ID,
            name="扉",
            description="t",
            object_type=ObjectTypeEnum.RESOURCE,
            state={"opened": True, "stock": 5},
            interactions=(),
        )
        vis = obj.visible_state()
        assert vis.get("opened") is True
        assert "stock" not in vis
