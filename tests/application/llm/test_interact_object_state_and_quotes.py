"""interact の説明が、引用符の中の名前をそのまま渡すと伝えることを保証する。"""

from __future__ import annotations

from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
    INTERACT_DEFINITION,
)


class TestInteractDescriptionMentionsQuoteRegime:
    """INTERACT_DEFINITION の target_label description が quote 規約に触れる。"""

    def test_target_label_description_included(self) -> None:
        """objectlabeldescription にクオート規約が含まれる。"""
        desc = INTERACT_DEFINITION.parameters["properties"]["target_label"]["description"]
        assert '"' in desc
        assert "囲ま" in desc or "クオート" in desc or "ダブルクォート" in desc

    def test_description_string(self) -> None:
        """description は静的文字列。"""
        desc = INTERACT_DEFINITION.parameters["properties"]["target_label"]["description"]
        assert isinstance(desc, str)
        assert "{" not in desc
