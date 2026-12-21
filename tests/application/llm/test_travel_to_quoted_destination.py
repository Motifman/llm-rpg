"""travel_to の説明が、引用符の中の名前をそのまま渡すと伝えることを保証する。"""

from __future__ import annotations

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
