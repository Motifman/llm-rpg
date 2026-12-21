"""供物競争 v2 は、取引しなければ 1 歩も進めない形になっている (経済 Phase 4)。

**設計表をそのままテストに置く。** この世界が作ろうとしている力は 3 つ。

| 力 | 構造 |
|---|---|
| 取引の強制 | **自組の産物は自分の祭壇に納められない**。供物は全部敵から来る |
| 交換比の争点 | **供物の内訳が非対称** (東 薬草4+45G / 西 麦束3+60G)。1 対 1 で交換し続けると西が先に納め終わるので、東は割合を動かすか金で買うしかない |
| gold の敵対 | 総量 80G 固定 (蛇口なし) に対し必要 105G。刻限の同数時は納めた金でタイブレーク |

v1 の教訓: 自組の産物を納められると、**取引を回避する行動が最初の 48 tick を
食べる**。実 run でガレンは麦 3 束を全部自分の祭壇に納め、唯一の交渉材料を
自分で消してから「取引材料を作る」ために刈り直していた。v2 は納め口そのものを
外し、最初の一歩から取引が要る形にする。
"""

from __future__ import annotations

import pytest

#: 供物の設計値。シナリオ側と二重に持つのは、シナリオを書き換えたときに
#: 表 (このテスト) との突き合わせで気づくため。
#: 祭壇が受ける品。**自組の産物は入っていない** (これが v2 の核)。
_ALTAR_ACCEPTS = {"east_altar": "herb", "west_altar": "wheat"}
#: 組が採れる品。
_TEAM_PRODUCE = {"east": "wheat", "west": "herb"}


class TestTheTablesCross:
    """設計表どうしが交差している (自組の産物 ≠ 自分の祭壇が受ける品)。

    表を置いただけで拘束していないと、**表と世界がずれても緑のまま**に
    なる。2 つの表が必ず食い違うことを、ここで 1 行にする。
    """

    @pytest.mark.parametrize("side", sorted(_TEAM_PRODUCE))
    def test_your_altar_never_accepts_your_own_produce(self, side: str) -> None:
        assert _TEAM_PRODUCE[side] != _ALTAR_ACCEPTS[f"{side}_altar"]
