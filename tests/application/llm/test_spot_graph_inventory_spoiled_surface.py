"""所持品 / 地面アイテムの spoiled 表示 (Phase D-3a)。

UI builder が is_spoiled エントリに「(腐敗)」を付けることと、
inventory_builder が (spec, is_spoiled) で集約することを確認する。
"""

from __future__ import annotations

from ai_rpg_world.application.world_graph.spot_graph_current_state_dtos import (
    SpotGraphGroundItemEntry,
    SpotGraphInventoryItemEntry,
)


class TestDtoDefaults:
    """DTO の default 値 (既存呼び出し側に無影響であること)。"""

    def test_inventory_entry_spoiled_default_false(self) -> None:
        """InventoryEntry の is spoiled default は False。"""
        entry = SpotGraphInventoryItemEntry(item_spec_id=1, name="x", quantity=1)
        assert entry.is_spoiled is False

    def test_ground_item_entry_spoiled_default_false(self) -> None:
        """GroundItemEntry の is spoiled default は False。"""
        entry = SpotGraphGroundItemEntry(item_instance_id=1, item_spec_id=1, name="x")
        assert entry.is_spoiled is False

    def test_inventory_entry_item_type_default_empty_string(self) -> None:
        """旧呼び出し側 (item_type を渡さない) には何のタグも付かないことを保証。"""
        entry = SpotGraphInventoryItemEntry(item_spec_id=1, name="x", quantity=1)
        assert entry.item_type == ""

    def test_inventory_entry_usage_hint_default_empty_string(self) -> None:
        """旧呼び出し側 (usage_hint を渡さない) は用途ヒントなしで従来表示になる。"""
        entry = SpotGraphInventoryItemEntry(item_spec_id=1, name="x", quantity=1)
        assert entry.usage_hint == ""

    def test_inventory_entry_category_default_empty_string(self) -> None:
        """旧呼び出し側 (category を渡さない) は item_type 由来表示へフォールバックする。"""
        entry = SpotGraphInventoryItemEntry(item_spec_id=1, name="x", quantity=1)
        assert entry.category == ""
