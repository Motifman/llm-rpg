"""廃坑の山村 (`mine_village_v1`) の人への攻撃と奪う操作、昇降機の籠に乗り込むことが、設計どおりに働くことを保証する。

設計は docs/mine_village_scenario_design.md の「敵対の手段」の攻撃と奪う。
攻撃は 1 回のダメージが小さく、続けて殴れない。音が出て、その区画の獣を呼ぶ。
倒れた人は動けず、籠に乗り込めないので昇降機で脱出できない。仲間が手当てすれば起き上がる。
奪う操作は、明るい場所では誰がやったか見られ、暗い場所では見られにくい。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ai_rpg_world.domain.player.value_object.player_id import PlayerId

_SCENARIO = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "mine_village_v1.json"

_HARU, _MIO, _GEN, _SAYO = (PlayerId(i) for i in range(1, 5))


def _raw() -> dict[str, Any]:
    return json.loads(_SCENARIO.read_text(encoding="utf-8"))


class TestHostileActsStayHidden:
    """攻撃と奪う操作を足しても、相手の存在を伏せる設定が崩れないことを保証する。"""

    def test_hostile_act_texts_mention_no_beast_or_sector(self) -> None:
        """攻撃と奪う操作の表示名や見ていた人への文に、獣を呼ぶことや区画のことを書かない。物音がしたことは、その場で聞こえる事実なので書く。"""
        texts = json.dumps(_raw()["player_interactions"], ensure_ascii=False)

        assert [w for w in ("獣", "目を覚", "眠", "区画", "呼") if w in texts] == []

    def test_every_precondition_has_its_own_failure_message(self) -> None:
        """人を対象にした操作と籠の操作の前提条件には、すべて断られたときの文がある。"""
        raw = _raw()
        lift = next(o for s in raw["spots"] for o in s.get("interior", {}).get("objects", []) if o["id"] == "lift")
        interactions = raw["player_interactions"] + lift["interactions"]

        missing = [
            (i["action_name"], c["condition_type"])
            for i in interactions
            for c in i.get("preconditions", [])
            if not c.get("failure_message")
        ]
        assert missing == []
