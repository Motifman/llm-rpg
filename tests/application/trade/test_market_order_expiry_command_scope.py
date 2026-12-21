"""市場注文期限切れの注文単位確定境界を保証する。"""

from unittest.mock import Mock

import pytest

from ai_rpg_world.application.trade.services.market_order_expiry_stage import (
    MarketOrderExpiryStage,
)
from ai_rpg_world.domain.common.value_object import WorldTick


def test_missing_scope_rejects_before_reading_the_market() -> None:
    """確定区間未配線なら期限切れ候補を読む前にstageを拒否する。"""
    market = Mock()
    market.expired_orders.side_effect = AssertionError("未配線時に期限切れ候補を読んではならない")
    market.expire_orders.side_effect = AssertionError("未配線時に旧一括更新を呼んではならない")
    stage = MarketOrderExpiryStage(market_service=market)

    with pytest.raises(RuntimeError, match="CommandScopeFactoryが未配線"):
        stage.run(WorldTick(1))

    market.expired_orders.assert_not_called()
    market.expire_orders.assert_not_called()
