"""inventory / ground_items 表記の ``""`` quote 化と、関連 tool description
への規約反映 (Y_after_pr_all_200tick 後続)。

Y_after_pr_all_200tick で観測された問題:
- ``spot_graph_use_item`` の失敗 6 件はすべて ``INVALID_TARGET_LABEL``
- inventory display は ``- 流木 x3 (素材・そのままは食べられない。焚き火などの材料) (腐敗)`` のような
  装飾サフィックス付き。LLM がサフィックスごと item_label に含めて
  渡してしまうと resolver で hit しない

PR #639 で travel_to に導入した ``""`` 規約 (= ``""`` で囲まれた値が
tool に渡す値) を、所持アイテム / 地面アイテム / 関連 4 tool に拡張する。

### 変更点

1. **inventory 表示**: ``- "流木" x3 (素材・そのままは食べられない。焚き火などの材料) (腐敗)`` のように
   item 名のみを ``""`` で囲む。x3 / 種別タグ / 腐敗 タグは囲まない
2. **ground_items 表示**: 同様に名前のみを ``""`` で囲む
3. **tool description**: use_item / drop_item / pickup_item / give_item /
   give_items の item_label / ground_item_label description で
   「``""`` 内の値をそのまま渡す」と明示

resolver の quote strip は PR #639 で導入済 → quote ごと渡されても OK。
"""

from __future__ import annotations

import pytest

from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
    DROP_ITEM_DEFINITION,
    GIVE_ITEM_DEFINITION,
    PICKUP_ITEM_DEFINITION,
    USE_ITEM_DEFINITION,
)


class TestUseItemDescriptionExplainsQuoteConvention:
    """use_item / drop_item / pickup_item / give_item / give_items の
    item_label description が ``""`` 規約を伝える。"""

    def _item_label_desc(self, defn) -> str:
        return defn.parameters["properties"]["item_label"]["description"]

    def test_use_item_label_included(self) -> None:
        """useitem の itemlabel にクオート規約が含まれる。"""
        desc = self._item_label_desc(USE_ITEM_DEFINITION)
        assert '"' in desc
        assert "囲ま" in desc or "クオート" in desc or "ダブルクォート" in desc, (
            'use_item の item_label に "" 規約が説明されていない'
        )

    def test_use_item_description_says_it_does_not_give_to_others(self) -> None:
        """use_item は自分が使う行為で、相手へ渡すには give_item が必要だと説明する。"""
        desc = USE_ITEM_DEFINITION.description
        assert "自分" in desc
        assert "相手には渡らない" in desc
        assert "渡すには give_item" in desc

    def test_drop_item_label_included(self) -> None:
        """dropitem の itemlabel にクオート規約が含まれる。"""
        desc = self._item_label_desc(DROP_ITEM_DEFINITION)
        assert '"' in desc
        assert "囲ま" in desc or "クオート" in desc or "ダブルクォート" in desc

    # PR-α (Y_after_pr639_640 後続): give_item は top-level item_label を
    # 持たなくなった (gives 配列常時)。「give_item の item_label 規約」は
    # gives entry の item_label description 側でカバーされる
    # (test_give_item_の_gives_entry_の_item_label_にも_クオート規約が含まれる)。

    def test_pickup_item_ground_item_label_included(self) -> None:
        """pickupitem の grounditemlabel にクオート規約が含まれる。"""
        desc = PICKUP_ITEM_DEFINITION.parameters["properties"]["ground_item_label"]["description"]
        assert '"' in desc
        assert "囲ま" in desc or "クオート" in desc or "ダブルクォート" in desc

    def test_give_item_gives_entry_item_label_included(self) -> None:
        """PR-α (Y_after_pr639_640 後続): give_item は batch-always
        (gives: [...]) に統合された。gives 配列内の item_label description
        にも quote 規約が伝達される。"""
        item_label_desc = GIVE_ITEM_DEFINITION.parameters["properties"]["gives"]["items"]["properties"]["item_label"][
            "description"
        ]
        assert '"' in item_label_desc
        assert "囲ま" in item_label_desc or "クオート" in item_label_desc or "ダブルクォート" in item_label_desc

    def test_drop_pickup_descriptions_hide_internal_terms(self) -> None:
        """drop/pickup の LLM 向け説明文には内部用語や不自然な対象名を出さない。"""
        descriptions = [
            DROP_ITEM_DEFINITION.description,
            DROP_ITEM_DEFINITION.parameters["properties"]["item_label"]["description"],
            DROP_ITEM_DEFINITION.parameters["properties"]["stealth"]["description"],
            PICKUP_ITEM_DEFINITION.description,
            PICKUP_ITEM_DEFINITION.parameters["properties"]["ground_item_label"]["description"],
            PICKUP_ITEM_DEFINITION.parameters["properties"]["stealth"]["description"],
        ]
        forbidden = (
            "地面アイテム",
            "spec",
            "instance",
            "ordinal",
            "witness_policy",
            "ACTOR_ONLY",
        )
        for desc in descriptions:
            assert not any(term in desc for term in forbidden), desc


class TestDescriptionsAreStatic:
    """全 description が静的文字列 (prefix cache 安全)。"""

    @pytest.mark.parametrize(
        "defn,prop",
        [
            (USE_ITEM_DEFINITION, "item_label"),
            (DROP_ITEM_DEFINITION, "item_label"),
            # PR-α: GIVE_ITEM は gives 配列常時になったため top-level に
            # item_label は無い。gives 配列内の item_label description は
            # 別テストで static 性を確認する必要は薄い (親 description が
            # static なら子も追随する構造)
            (PICKUP_ITEM_DEFINITION, "ground_item_label"),
        ],
    )
    def test_description_is_static_string_without_placeholders(self, defn, prop) -> None:
        """description は str 型で placeholder なし。"""
        desc = defn.parameters["properties"][prop]["description"]
        assert isinstance(desc, str)
        assert "{" not in desc
