"""busy 中の "heavy tool" で travel が中断されることの検証。

free tool (speech / memo / listen / wait / explore) は通常通り通る。
heavy tool (interact / use_item / attack / travel_to / give / pickup / drop)
が来ると travel をキャンセルして current_spot で at_rest に戻す。
"""

from __future__ import annotations

from ai_rpg_world.application.llm.tool_constants import (
    TOOL_NAME_SPEECH,
    TOOL_NAME_SPOT_GRAPH_INTERACT,
    TOOL_NAME_SPOT_GRAPH_LISTEN,
    TOOL_NAME_SPOT_GRAPH_TRAVEL_TO,
    TOOL_NAME_SPOT_GRAPH_USE_ITEM,
    TOOL_NAME_SPOT_GRAPH_WAIT,
)


class TestBusyInterruptCategorization:
    """_BUSY_FREE_TOOLS の境界を検証する (構造的テスト)。"""

    def test_busy_free_tools_tool_included(self) -> None:
        """BUSYFREETOOLS に想定の tool が含まれる。"""
        from ai_rpg_world.application.llm.services.world_llm_turn.wiring import WorldLlmWiring

        free = WorldLlmWiring._BUSY_FREE_TOOLS
        assert TOOL_NAME_SPEECH in free
        assert TOOL_NAME_SPOT_GRAPH_LISTEN in free
        assert TOOL_NAME_SPOT_GRAPH_WAIT in free

    def test_tool_busy_free_tools_not_included(self) -> None:
        """重い tool は BUSYFREETOOLS に含まれない。"""
        from ai_rpg_world.application.llm.services.world_llm_turn.wiring import WorldLlmWiring

        free = WorldLlmWiring._BUSY_FREE_TOOLS
        for tool in (
            TOOL_NAME_SPOT_GRAPH_TRAVEL_TO,
            TOOL_NAME_SPOT_GRAPH_INTERACT,
            TOOL_NAME_SPOT_GRAPH_USE_ITEM,
        ):
            assert tool not in free
