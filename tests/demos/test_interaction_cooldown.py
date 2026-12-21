"""station_drill が、襲う行為に再使用の間隔を宣言していることを保証する。"""

from __future__ import annotations

import json
from pathlib import Path

_DRILL = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "station_drill.json"


#: station_drill が宣言している間隔。
#:
#: 5 から 15 に伸ばした。run 010 の殺害間隔は 6 と 8 で、**5 では一度も
#: 引っかからなかった** (縛りとして働いていなかった)。1 人あたり 0.3〜1.2 手/tick
#: しか動けないので、5 tick では死体を見つける手番すら回ってこない。
_DECLARED_COOLDOWN = 15


class TestTheDeclarationIsChecked:
    """書き方の間違いを読み込み時に落とす。"""

    def test_the_drill_declares_one(self) -> None:
        """station_drill が実際に宣言している。

        tmp_path の書き換えだけで通ると、**本物のシナリオに入れ忘れていても
        緑になる**。
        """
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        declared = {i["action_name"]: i.get("cooldown_ticks", 0) for i in raw["player_interactions"]}

        assert declared["strike_down"] == _DECLARED_COOLDOWN
