"""意味ラベルが、表示だけでなく解決の入口まで届くことを保証する。

## 宣言の半分しか届いていなかった

design_decisions #38 は「裸の識別子から意味を推測させたのが `take` 誤読の
原因」と結論し、**選択前の表示**に `display_label` を必須の意味情報として
足した。しかし解決側は直っていない。

    表示:   [麦を刈り取る (reap_wheat), 水をやる (water_field)]
    target: available_interactions=("reap_wheat", "water_field")

同じ 1 つの宣言から作られるのに、**片方だけが意味を落としている**。
action_name を選び直す判断はこの target を入力にするので、意味の無い
識別子の列から意味を読み取れという、#38 が直したはずの状態が残る。

## シナリオではなく builder を見る

保証するのは「あるシナリオの reap_wheat にラベルが在ること」ではない。
シナリオが何を宣言していても、**表示に出た対が解決側にも同じ対で載る**
ことを見る。そのため同梱シナリオは一切読まず、snapshot を直接組む。

ラベルが在ること自体は `parse_interactions.py` が読み込み時に全シナリオへ
強制しているので、ここでは重ねて見ない。
"""

from __future__ import annotations

import pytest

from ai_rpg_world.application.llm.contracts.dtos import ToolRuntimeTargetDto


class TestInteractionLabelsReachTheResolver:
    """表示に出た display_label が、同じ操作の対として解決用 target にも載ることを保証する。"""

    def test_label_for_an_action_that_is_not_offered_is_rejected_at_construction(
        self,
    ) -> None:
        """候補に無い action_name のラベルを渡すと、target の構築時点で ValueError になる。"""
        with pytest.raises(ValueError):
            ToolRuntimeTargetDto(
                label="OBJ1",
                kind="spot_graph_object",
                display_name="納屋の鍵箱",
                available_interactions=("open_lid",),
                interaction_labels=(("count_supplies_pretend", "物資を数える"),),
            )
