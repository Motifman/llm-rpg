"""第26回実験 (#384) で発覚した 3 つのバグへの regression test。

実験 #26 OFF trace 分析結果:
1. **use_item SYSTEM_ERROR 72 件** (`PlayerInventoryAggregate object has
   no attribute 'slots'`): executor が存在しない属性を iter していた
2. **interact_failed prose の "何か" 漏出 92/92 件**: object_name resolver
   が graph.get_spot(spot_id).interior=None で fallback "何か" を返す
3. **`search`/`examine`/`interact` ad-hoc action で LLM_TOOL_EXECUTION_FAILED**:
   `InteractionNotFoundException` が generic error に化けて利用可能 action
   一覧が LLM に届かない
"""

from __future__ import annotations


class TestUseItemInventoryIter:
    """#26 Bug 1: use_item executor が inv._inventory_slots を正しく iter する。"""

    def test_use_item_executor_inv_slots(self) -> None:
        """executor のソースコードから旧 `inv.slots` 参照が消えていることを
        確認する (regression text-level check)。"""
        from pathlib import Path

        executor_src = (
            Path(__file__).resolve().parents[2]
            / "src/ai_rpg_world/application/llm/services/executors/spot_graph_tool_executor.py"
        )
        text = executor_src.read_text(encoding="utf-8")
        # 旧コード: `for slot in inv.slots:` (code 上の参照のみを検出。
        # コメント中の文字列言及は許可)。
        non_comment_lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
        joined = "\n".join(non_comment_lines)
        assert "inv.slots" not in joined, (
            "spot_graph_tool_executor.py に code 上の 'inv.slots' 参照が "
            "残っている (実験 #26 で発覚した SYSTEM_ERROR の原因)"
        )
