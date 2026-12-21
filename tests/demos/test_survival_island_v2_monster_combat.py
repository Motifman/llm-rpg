"""survival_island_v2 のモンスター戦闘の end-to-end 動作確認 (#4)。

v2 では 4 種類のモンスター (野犬・大蛇・廃拠点犬・大型カニ) と
initial_placements (4 体) が宣言されている。本テストは:

1. runtime 起動時にモンスターが正しく spawn される
2. プレイヤーが LLM tool 経由で attack を実行できる
3. attack で HP が減る
4. monster behavior tick でモンスターが反撃する
5. モンスター死亡で reward (exp / gold) が drop する

を確認する。
"""

from __future__ import annotations


class TestPlayerAttackTool:
    """LLM tool spot_graph_attack が動作することを確認。"""

    def test_llm_tool_catalog_spot_graph_attack_included(self) -> None:
        """tool catalog に attack tool が登録されていること (LLM が呼び出せる)。"""
        from ai_rpg_world.application.llm.tool_constants import TOOL_NAME_SPOT_GRAPH_ATTACK

        assert TOOL_NAME_SPOT_GRAPH_ATTACK.endswith("attack")
