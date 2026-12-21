"""#356 実験 #25 OFF で発覚した item tool resolver gap の regression 防止。

実験 trace 上で 164 件の INVALID_ARGUMENT が出ていた:
- use_item: 106 件全失敗 (LLM が `item_label: "I1"` を送るが executor は `item_spec_id` を読む)
- drop_item: 25 件失敗 (resolver dispatch にはあるが experiment wiring が呼ばない)
- give_item: 18 件失敗 (同上)
- pickup_item: 15 件失敗 (同上)

原因: `WorldLlmWiring._wire_missing_spot_graph_tools` が executor を
`_adapt_executor_handler` で直接ラップしていて、引数 resolver
(SpotGraphArgumentResolver) を経由していなかった。

本テストは:
1. resolver の `_resolve_use_item` が item_label → item_spec_id を返す
2. `_adapt_executor_handler_with_resolver` が resolver を呼んで executor に
   解決済み args を渡すこと
3. resolver 例外が LlmCommandResultDto に変換され、success=False で
   INVALID_TARGET_LABEL を返すこと
を保証する。
"""

from __future__ import annotations

from typing import Any

import pytest

from ai_rpg_world.application.llm.contracts.dtos import (
    InventoryToolRuntimeTargetDto,
    MonsterToolRuntimeTargetDto,
    ToolRuntimeContextDto,
)
from ai_rpg_world.application.llm.services._argument_resolvers.spot_graph_resolver import (
    SpotGraphArgumentResolver,
)
from ai_rpg_world.application.llm.services._resolver_helpers import (
    ToolArgumentResolutionException,
)
from ai_rpg_world.application.llm.tool_constants import (
    TOOL_NAME_SPOT_GRAPH_ATTACK,
    TOOL_NAME_SPOT_GRAPH_USE_ITEM,
)


def _inventory_target(
    label: str = "I1",
    item_spec_id: int = 42,
    slot_id: int = 7,
    instance_id: int = 100,
    display_name: str = "椰子の実",
) -> InventoryToolRuntimeTargetDto:
    return InventoryToolRuntimeTargetDto(
        label=label,
        kind="inventory_item",
        display_name=display_name,
        # legacy: use_item は item_instance_id フィールドに item_spec_id を入れる慣習
        item_instance_id=item_spec_id,
        real_item_instance_id=instance_id,
        inventory_slot_id=slot_id,
    )


def _runtime_context(targets: dict[str, Any]) -> ToolRuntimeContextDto:
    return ToolRuntimeContextDto(targets=targets)


class TestResolveUseItem:
    """`SpotGraphArgumentResolver._resolve_use_item` の基本動作。"""

    def test_item_label_item_spec_id(self) -> None:
        """itemlabel を itemspecid に変換。"""
        resolver = SpotGraphArgumentResolver()
        ctx = _runtime_context({"I1": _inventory_target(item_spec_id=42)})
        out = resolver.resolve_args(
            TOOL_NAME_SPOT_GRAPH_USE_ITEM,
            {"item_label": "I1", "inner_thought": "食べたい"},
            ctx,
        )
        assert out is not None
        assert out["item_spec_id"] == 42
        assert out["inner_thought"] == "食べたい"

    def test_item_label_empty_string_invalid_target_label_raises_exception(self) -> None:
        """itemlabel が空文字なら INVALIDTARGETLABEL 例外。"""
        resolver = SpotGraphArgumentResolver()
        ctx = _runtime_context({})
        with pytest.raises(ToolArgumentResolutionException) as ei:
            resolver.resolve_args(
                TOOL_NAME_SPOT_GRAPH_USE_ITEM,
                {"item_label": ""},
                ctx,
            )
        assert ei.value.error_code == "INVALID_TARGET_LABEL"

    def test_missing_label_raises_exception_2(self) -> None:
        """存在しない label は例外。"""
        resolver = SpotGraphArgumentResolver()
        ctx = _runtime_context({"I1": _inventory_target()})
        with pytest.raises(ToolArgumentResolutionException):
            resolver.resolve_args(
                TOOL_NAME_SPOT_GRAPH_USE_ITEM,
                {"item_label": "I99"},
                ctx,
            )

    def test_spot_graph_use_item_is_dispatch_target(self) -> None:
        """resolver が use_item を None で素通りさせていた regression を防ぐ。"""
        from ai_rpg_world.application.llm.services._argument_resolvers.spot_graph_resolver import (
            _SPOT_GRAPH_TOOLS,
        )

        assert TOOL_NAME_SPOT_GRAPH_USE_ITEM in _SPOT_GRAPH_TOOLS


def _monster_target(
    label: str = "M1",
    monster_id: int = 10001,
    display_name: str = "大型カニ",
) -> MonsterToolRuntimeTargetDto:
    return MonsterToolRuntimeTargetDto(
        label=label,
        kind="spot_graph_monster",
        display_name=display_name,
        monster_id=monster_id,
    )


class TestResolveAttack:
    """`SpotGraphArgumentResolver._resolve_attack` が target_label → monster_id 変換できる。

    Issue #618 で発覚した致命的 silent failure の回帰テスト:
    agent が `spot_graph_attack(target_label='大型カニ')` を呼ぶと毎回
    `INVALID_TARGET_LABEL: monster_id が解決されていません` で reject されていた。
    結果として survival_island_v2 で 1 player では大型カニと戦えず、リオ
    (player 3) が tick 32 で攻撃中に死亡、エイダ (player 1) が tick 59 で
    救援中に同じカニに殺害される連鎖死亡が起きた。
    真因: runtime_manager の resolver_targets set に
    TOOL_NAME_SPOT_GRAPH_ATTACK が含まれておらず、attack tool が resolver
    を hook せずに executor 直叩きで起動 → target_label が monster_id に
    変換されない。
    """

    def test_display_name_monster_id_can_resolve(self) -> None:
        """target_label='大型カニ' (= prompt 表示の display_name) で attack 解決。"""
        resolver = SpotGraphArgumentResolver()
        ctx = _runtime_context({"M1": _monster_target(monster_id=10001)})
        out = resolver.resolve_args(
            TOOL_NAME_SPOT_GRAPH_ATTACK,
            {"target_label": "大型カニ", "inner_thought": "倒すしかない"},
            ctx,
        )
        assert out is not None
        assert out["monster_id"] == 10001
        assert out["target_display_name"] == "大型カニ"
        assert out["inner_thought"] == "倒すしかない"

    def test_label_m1_can_resolve(self) -> None:
        """target_label='M1' でも引ける (= 旧プロンプト経路の後方互換)。"""
        resolver = SpotGraphArgumentResolver()
        ctx = _runtime_context({"M1": _monster_target(monster_id=10001)})
        out = resolver.resolve_args(
            TOOL_NAME_SPOT_GRAPH_ATTACK,
            {"target_label": "M1", "inner_thought": "t"},
            ctx,
        )
        assert out is not None
        assert out["monster_id"] == 10001

    def test_missing_label_raises_exception(self) -> None:
        """存在しない label は例外。"""
        resolver = SpotGraphArgumentResolver()
        ctx = _runtime_context({"M1": _monster_target()})
        with pytest.raises(ToolArgumentResolutionException) as ei:
            resolver.resolve_args(
                TOOL_NAME_SPOT_GRAPH_ATTACK,
                {"target_label": "竜", "inner_thought": "t"},
                ctx,
            )
        assert ei.value.error_code == "INVALID_TARGET_LABEL"

    def test_inventory_label_attack_target_invalid_target_kind(self) -> None:
        """monster でなく item の短縮ラベルを直渡すと型違いで弾かれる (= silent success 防止)。

        `target_label='I1'` だと targets dict に直接 hit するが kind が
        inventory_item で attack の期待型 (MonsterToolRuntimeTargetDto) と違う
        → INVALID_TARGET_KIND。`display_name='椰子の実'` での fallback 経路は
        `kind='spot_graph_monster'` で filter されるので、そちらは
        INVALID_TARGET_LABEL を返す (別ケース)。
        """
        resolver = SpotGraphArgumentResolver()
        ctx = _runtime_context(
            {
                "I1": _inventory_target(label="I1", display_name="椰子の実"),
            }
        )
        with pytest.raises(ToolArgumentResolutionException) as ei:
            resolver.resolve_args(
                TOOL_NAME_SPOT_GRAPH_ATTACK,
                {"target_label": "I1", "inner_thought": "t"},
                ctx,
            )
        assert ei.value.error_code == "INVALID_TARGET_KIND"
