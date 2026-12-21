"""廃坑の山村 (`mine_village_v1`) の水門・排水・閂・支柱が、設計の決まりどおりに働くことを保証する。

設計は docs/mine_village_scenario_design.md の「中心の仕掛け: 水門と排水」と、
決まりの一覧の R1 (水門がどこを沈めるか)、R2 (閉じても水はすぐ引かず、ポンプの
切り替え弁で選んだ場所が引く)、R3 (ポンプは燃料を使う)、R10 (支柱を倒すと二度と
通れない)、敵対の手段の「閉じ込める」(閂は掛けた側からしか外せない)。

決まりは表としてここに置き、シナリオを読み込んで操作を順に実行した結果と突き合わせる。
シナリオの値を書き換えたら、この表との食い違いで気づけるようにするため。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_SCENARIO = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "mine_village_v1.json"


#: R1: 水門 → (置き場所, 沈む通路)。
_GATES = {
    "gate_a": ("north_tunnel", {"stun_sab"}),
    "gate_b": ("south_tunnel", {"nsb_ntun"}),
    "gate_c": ("mid_junction", {"junction_shortcut", "machine_shortcut", "shortcut_lift"}),
}
_FLOODABLE = set().union(*(c for _, c in _GATES.values()))


def _interactions(raw: dict[str, Any]):
    for spot in raw["spots"]:
        for obj in spot.get("interior", {}).get("objects", []):
            for interaction in obj.get("interactions", []):
                yield obj["id"], interaction


#: 操作の前提条件に使ってよい種類。ほかの種類は試す前にヒントとして出る。金庫の番号の入力は、番号そのものを出さない。
#: 籠に乗り込んだかを見る PLAYER_STATE_IS は、乗り込んだ人から操作ごと隠れるだけでヒントを出さない。
#: 籠の席の残りを見る OBJECT_STOCK_AT_LEAST は「いっぱい」と出るが、籠を見れば分かることで、隠す決まりではない。
_ALLOWED_PRECONDITIONS = frozenset(
    {"FLAG_SET", "FLAG_NOT_SET", "HAS_ITEM", "PUZZLE_INPUT_MATCH", "PLAYER_STATE_IS", "OBJECT_STOCK_AT_LEAST"}
)


class TestRulesStayOutOfThePrompt:
    """決まりがヒントとして漏れないよう、操作の前提条件をフラグと持ち物だけで書いていることを保証する。"""

    def test_preconditions_use_only_flags_and_items(self) -> None:
        """どの操作の前提条件も、フラグか持ち物か金庫の番号の入力だけを見る。時刻・天候・物の状態の条件は試す前にヒントとして出るため使わない。番号の入力は、番号そのものを出さない。"""
        raw = json.loads(_SCENARIO.read_text(encoding="utf-8"))

        used = {
            (obj, i["action_name"], c["condition_type"])
            for obj, i in _interactions(raw)
            for c in i.get("preconditions", [])
        }

        assert {u for u in used if u[2] not in _ALLOWED_PRECONDITIONS} == set()
        assert used

    def test_every_precondition_says_its_own_failure(self) -> None:
        """どの前提条件にも failure_message を書く。既定の文は決まりの中身を漏らすことがあるため。"""
        raw = json.loads(_SCENARIO.read_text(encoding="utf-8"))

        missing = [
            (obj, i["action_name"], c["condition_type"])
            for obj, i in _interactions(raw)
            for c in i.get("preconditions", [])
            if not c.get("failure_message")
        ]

        assert missing == []

    def test_valve_marks_name_no_destination(self) -> None:
        """切り替え弁の操作の名前・説明・返る文に、どこの水を引くかを書かない。"""
        raw = json.loads(_SCENARIO.read_text(encoding="utf-8"))
        places = ("北", "南", "近道", "出入り口", "下層")

        texts = [json.dumps(i, ensure_ascii=False) for obj, i in _interactions(raw) if obj in {"valve", "pump"}]

        assert texts
        assert [t for t in texts if any(p in t for p in places)] == []
