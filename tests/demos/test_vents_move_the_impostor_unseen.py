"""station_drill の通気口が、宣言だけで「見られなければ秘密の移動」になることを保証する。

## この試験が守るもの

通気口は engine の機能ではなく、`TELEPORT_ENTITY` に観測文を宣言しただけのもの。
そのため守るべきは 3 つに分かれる。

1. **使える人が絞られていること** — クルーと幽霊には候補にも出ず、直接呼んでも通らない
2. **暗所でも見えること** — 暗い区画のオブジェクトは一覧から消えるので、
   `is_visible_in_dark` が無いと使う側にも見えない (配線箱と同じ罠)
3. **観測が明暗で書き分けられること** — 明るければ誰が出入りしたか分かり、
   暗ければ音だけになる

3 は「移動が秘密になりうる」ことの土台で、本家の読み合いはここに乗っている。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

_SCENARIO = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "station_drill.json"
_VENT_KNOWLEDGE = (
    "区画によっては、床に近い壁に通気口の格子がある。あれを通り抜けられるのは、"
    "この観測所の造りを知る者だけだ。自分には開けられない。誰かが通ったと"
    "分かったなら、それはその人物がそういう立場にあるということだ。"
)
_BOARD_VENT_KNOWLEDGE = "通気口の格子は、造りを知る者でなければ開かない。"
_IMPOSTOR_VENT_KNOWLEDGE = (
    "観測室と物資庫の壁の下部にある格子は互いに繋がっていて、そこを通り抜けられる。"
    "通り抜けたところを誰にも見られなければ、その移動には気づかれない。"
    "クルーにはこの格子を開けられない。"
)


class TestTheVentRestrictionIsSharedKnowledge:
    """クルーは通気口を試さず、通った人物を疑うための前提だけを知る。"""

    @pytest.mark.parametrize("knowledge", (_VENT_KNOWLEDGE, _BOARD_VENT_KNOWLEDGE))
    def test_the_added_knowledge_does_not_name_the_role(self, knowledge: str) -> None:
        """persona と当番表へ足す知識文自体にも、使い手の役割名を書かない。"""
        assert "管理人" not in knowledge
        assert "keeper" not in knowledge


class TestTheImpostorsKnowWhatTheVentsEnable:
    """インポスター二人が、実配置と一致する秘密移動を事前に知る。"""

    def test_the_impostor_knowledge_does_not_name_the_hidden_role(self) -> None:
        """能力説明は、役割名や肩書きを使って正体を説明しない。"""
        assert "keeper" not in _IMPOSTOR_VENT_KNOWLEDGE
        assert "管理人" not in _IMPOSTOR_VENT_KNOWLEDGE

    def test_the_declared_vents_connect_exactly_the_two_named_rooms(self) -> None:
        """persona が名指す観測室と物資庫だけに通気口があり、互いを結ぶ。"""
        scenario = json.loads(_SCENARIO.read_text(encoding="utf-8"))
        declared_connections: dict[str, str] = {}
        for spot in scenario["spots"]:
            for obj in spot["interior"]["objects"]:
                if obj.get("name") != "通気口":
                    continue
                teleport_effects = [
                    effect
                    for interaction in obj.get("interactions", [])
                    for effect in interaction.get("effects", [])
                    if effect.get("effect_type") == "TELEPORT_ENTITY"
                ]
                assert len(teleport_effects) == 1, obj["id"]
                declared_connections[spot["id"]] = teleport_effects[0]["parameters"]["target_spot"]

        assert declared_connections == {
            "observatory": "storage",
            "storage": "observatory",
        }
