"""travel_to の destination_label 解決を edge/spot 名衝突に耐えるよう強化したか
を検証する (Y_after_pr_all_200tick 後続)。

Y_after_pr_all_200tick で observe された問題:
- ``spot_graph_travel_to`` の失敗 14 件はすべて ``INVALID_DESTINATION_LABEL``
- inner_thought では LLM は行き先の spot 名を正しく把握している (例:
  「拠点方面へ向かう」「森の広場で待っている」)
- しかし渡している値は edge 名 (= ``connection_name``) で、prompt の
  ``- 浜辺の砂道 → 拠点（通行可）`` の左側を選んでいる
- 致命的なのは「森への入口 → 森の入口」のように edge 名と spot 名が
  "の/への" 1 文字違いのケース。LLM は判断できない

prompt の表記 (= 動的セクション側) と tool description (= 静的セクション側)
の両方を直し、加えて resolver にも shadow entry / quote strip の安全網を
入れる。

### 変更点

1. **prompt 表記**: ``- 浜辺の砂道 → "拠点"（通行可）`` のように右側
   (= 渡すべき spot 名) を ``""`` で囲む。LLM は「``""`` 内が tool に
   渡す値」という汎用規約で読める
2. **tool description**: destination_label の description で
   「``""`` で囲まれた spot 名をそのまま渡す」と明示
3. **resolver の quote strip**: LLM が ``'"拠点"'`` のように quote ごと
   渡しても resolve できる
4. **shadow entry**: 接続先 1 件につき edge 名でも引ける shadow target を
   登録する。これにより LLM が誤って edge 名を渡しても resolver が
   destination spot に飛ばす (silent rescue)。``list_destination_labels``
   からは ``__edge_`` prefix で除外
"""

from __future__ import annotations

from ai_rpg_world.application.llm.services._argument_resolvers.spot_graph_resolver import (
    _normalize_label_candidates,
)
from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
    TRAVEL_TO_DEFINITION,
)


class TestTravelToDescriptionExplainsQuoteConvention:
    """tool description が ``""`` 規約を伝える。"""

    def test_destination_label_description_included(self) -> None:
        """『現在の状況の "..." で囲まれた spot 名をそのまま渡す』のような
        記述で、prompt 表記と引数の対応を明示する。"""
        desc = TRAVEL_TO_DEFINITION.parameters["properties"]["destination_label"]["description"]
        # ``""`` が prompt 上の規約として登場することを明示
        assert '"' in desc, "description に quote の例示がない"
        # 説明文脈: 「囲まれた」「クオート」「\"\"」のいずれかを含む
        assert "囲ま" in desc or "クオート" in desc or "ダブルクォート" in desc, (
            '「"" で囲まれた値を渡す」規約が説明されていない'
        )

    def test_destination_label_description_string(self) -> None:
        """description は static (prefix cache 安全)。"""
        desc = TRAVEL_TO_DEFINITION.parameters["properties"]["destination_label"]["description"]
        assert isinstance(desc, str)
        assert "{" not in desc, "placeholder の疑い"


class TestNormalizeLabelCandidatesStripsQuotes:
    """LLM が ``""`` ごと渡してきた場合の strip フォールバック。"""

    def test_around_strip(self) -> None:
        """``'"拠点"'`` のように quote ごと渡されても解決できるよう、
        normalize 段階で剥がす。"""
        candidates = _normalize_label_candidates('"拠点"')
        assert "拠点" in candidates, "quote 剥がしの候補がない"

    def test_includes_quote(self) -> None:
        """既存挙動を壊さない: quote なしの入力は素通り。"""
        candidates = _normalize_label_candidates("拠点")
        assert "拠点" in candidates
