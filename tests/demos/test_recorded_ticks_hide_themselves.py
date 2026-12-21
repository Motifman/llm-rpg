"""手番を記録した state key は、作家が何と名付けても prompt に出ない。

## 名前で守っていた

``SpotObject.visible_state`` に、隠す key の名前が 1 つ直書きされていた。

    _REACTIVE_LAST_HARVEST_TICK_STATE_KEY = "last_harvest_tick"

流木や木の実は ``last_harvest_tick`` という名前を選んだので守られていた。
**別の名前を選んだ物体は守られていない。**

## もう漏れている

survival_island_v2 / v2_short / v3_coop / v4_coop の焚き火跡が、実際に
こう出ている。

    - "焚き火跡" (lit=false, last_lit_tick=-100) — 石を組んだ焚き火跡。

``last_lit_tick`` と名付けただけで守りを外れた。``signal_fire_pit`` の
``lit_at_tick`` も同じ。``-100`` は「ずっと昔」を表す番兵値で、読んだ
エージェントには意味の無い数字が並ぶだけになる。

``tick`` は世界の中に無い語 (#892)。世界の中の人が「手番」を数えている
はずがない。

## 名前ではなく仕組みで守る

守るべきは「``last_harvest_tick`` という綴り」ではなく「**手番を記録する
効果が書いた key**」。名前は作家の自由で、engine が当てにいくものではない。

読み込み時に、物体の interaction から ``RECORD_OBJECT_STATE_TICK`` が書く
``state_key`` を集めて ``hidden_state_keys`` に足す。**書けば自動で伏せ
られる**ので、作家も engine も名前を覚えなくてよい。

JSON に ``hidden_state_keys`` を書かせる案は採らない。書き忘れが即漏洩に
なる。``spot_object.py`` のコメントに「per-object 設定に頼ると設定漏れで
漏れる (既知回帰)」とあり、**同じ失敗を一度している**。

## engine の名前なら直書きしてよい

``stock`` / ``stock_tick`` 等の備蓄プール key は消さない。あれは engine 自身が
書き込む key で、名前は engine の語彙。

    engine が自分で作る名前はハードコードしてよい。
    シナリオが決める名前をハードコードしてはいけない。
"""

from __future__ import annotations

import json
from pathlib import Path


def _recorded_player_tick_keys(scenario_path: Path) -> dict[str, set[str]]:
    """物体ごとに「本人の手番を記録する効果が書く key」を宣言から集める。

    本人の state は物体ごとに分かれていないが、**どの場所へ行けば書けるか**は
    物体で決まるので、確かめる場所を得るために物体単位で持つ。
    """
    data = json.loads(scenario_path.read_text(encoding="utf-8"))
    by_object: dict[str, set[str]] = {}
    for spot in data.get("spots", []):
        for obj in (spot.get("interior") or {}).get("objects", []):
            for interaction in obj.get("interactions", []):
                for effect in interaction.get("effects", []):
                    if effect.get("effect_type") != "RECORD_PLAYER_STATE_TICK":
                        continue
                    state_key = (effect.get("parameters") or {}).get("state_key")
                    if state_key:
                        by_object.setdefault(obj["id"], set()).add(state_key)
    # 対人 interaction は物体に紐づかないため、専用の分類名で保持する。
    # ここを走査しないと、物体側だけを見た総当たり試験が緑のまま空回りする。
    for interaction in data.get("player_interactions", []) or []:
        for effect in interaction.get("effects", []) or []:
            if effect.get("effect_type") != "RECORD_PLAYER_STATE_TICK":
                continue
            state_key = (effect.get("parameters") or {}).get("state_key")
            if state_key:
                by_object.setdefault("__player_interactions__", set()).add(state_key)
    return by_object


class TestTheOwnStateSectionKeepsItsRecordedTicksToItself:
    """本人の状態の節にも、手番を記録する key が出ない。

    物体 state だけ直しても足りなかった。``RECORD_PLAYER_STATE_TICK`` は本人の
    state に書き、そちらは別の経路で表示される。**同じ基盤機能なのに名前空間で
    守りが違う**と、作家はどちらで書いたかを覚えていないといけない (codex の
    指摘)。

    書き込み自体は香や日課の前提条件を通す必要があるので、ここでは**書かれた
    後の状態**を作って表示だけを見る。防いでいるのは表示であって、書き込みでは
    ない。
    """

    def test_the_audit_collects_ticks_from_player_interactions(self, tmp_path: Path) -> None:
        """対人 interaction の走査を外すと、監査自身の試験が落ちる。"""
        scenario = {
            "spots": [],
            "player_interactions": [
                {
                    "action_name": "help",
                    "effects": [
                        {
                            "effect_type": "RECORD_PLAYER_STATE_TICK",
                            "parameters": {"state_key": "helped_at_tick"},
                        }
                    ],
                }
            ],
        }
        path = tmp_path / "player_interaction_tick.json"
        path.write_text(json.dumps(scenario), encoding="utf-8")

        assert _recorded_player_tick_keys(path) == {"__player_interactions__": {"helped_at_tick"}}


class TestEachLayerHoldsOnItsOwn:
    """2 段の守りを、1 段ずつ確かめる。

    観測から見ると 2 段が重なっているので、**どちらか片方を壊しても観測は
    無事**になる。それでは片方が壊れたことに気付けないので、段ごとに見る。
    """

    def test_the_effect_hides_a_key_it_writes_into_another_object(self) -> None:
        """別の物体に手番を書き込むと、書かれた側の伏せる集合に入る。

        読み込み時の導出は自分に書く宣言しか拾えない。**別の物体を指す経路は
        ここでしか守れない。**
        """
        from ai_rpg_world.domain.common.value_object import WorldTick
        from ai_rpg_world.domain.world_graph.entity.spot_interior import SpotInterior
        from ai_rpg_world.domain.world_graph.entity.spot_object import SpotObject
        from ai_rpg_world.domain.world_graph.enum.interaction_effect_type import (
            InteractionEffectTypeEnum,
        )
        from ai_rpg_world.domain.world_graph.enum.spot_object_type import (
            SpotObjectTypeEnum,
        )
        from ai_rpg_world.domain.world_graph.service.world_graph_effect_service import (
            WorldGraphEffectService,
        )
        from ai_rpg_world.domain.world_graph.value_object.interaction_effect import (
            InteractionEffect,
        )
        from ai_rpg_world.domain.world_graph.value_object.spot_object_id import (
            SpotObjectId,
        )

        def _object(object_id: int, name: str) -> SpotObject:
            return SpotObject(
                object_id=SpotObjectId.create(object_id),
                name=name,
                description="",
                object_type=SpotObjectTypeEnum.OTHER,
                state={},
                interactions=(),
            )

        lever, furnace = _object(1, "レバー"), _object(2, "炉")
        interior = SpotInterior(
            sub_locations=(),
            objects=(lever, furnace),
            ground_items=(),
            discoverable_items=(),
        )
        effect = InteractionEffect(
            effect_type=InteractionEffectTypeEnum.RECORD_OBJECT_STATE_TICK,
            parameters={"state_key": "started_at_tick", "object_id": 2},
        )

        result = WorldGraphEffectService().apply_effects(
            interior=interior,
            acting_object=lever,
            effects=[effect],
            world_flags=frozenset(),
            current_tick=WorldTick(9),
        )

        written = next(obj for obj in result.new_interior.objects if int(obj.object_id) == 2)
        assert written.state["started_at_tick"] == 9
        assert "started_at_tick" in written.hidden_state_keys
        assert written.visible_state() == {}


class TestTheEngineOwnedNamesStayHardcoded:
    """engine 自身が書き込む key の直書きは残す。"""

    def test_the_stock_pool_keys_are_still_excluded_by_name(self) -> None:
        """備蓄プールの key は、宣言が無くても名前で除外され続ける。

        あれは engine が書き込む key で、名前は engine の語彙。シナリオが
        決めた名前を当てにいくのとは別の話で、混同すると今度は ``stock=0``
        が漏れる。生値のまま出ると、lazy 再生を計算しないので「0 なのに
        採れる」矛盾が見える。
        """
        from ai_rpg_world.domain.world_graph.entity.spot_object import SpotObject
        from ai_rpg_world.domain.world_graph.enum.spot_object_type import (
            SpotObjectTypeEnum,
        )
        from ai_rpg_world.domain.world_graph.value_object.spot_object_id import (
            SpotObjectId,
        )

        obj = SpotObject(
            object_id=SpotObjectId.create(1),
            name="木の実の茂み",
            description="",
            object_type=SpotObjectTypeEnum.OTHER,
            state={"stock": 0, "stock_tick": 12, "ripe": True},
            interactions=(),
        )

        assert obj.visible_state() == {"ripe": True}

    def test_a_name_alone_no_longer_hides_anything(self) -> None:
        """記録する宣言が無ければ、``last_harvest_tick`` でも伏せられない。

        名前による守りが残っていると、**導出のほうが壊れても流木だけは救われ
        続ける**ので、壊れたことに気付けない。守りは 1 か所に寄せる。

        この物体は手番を記録する操作を持たないので、``last_harvest_tick`` は
        ただの作家の自由 state として扱われる (``cursed=true`` と同じ)。
        """
        from ai_rpg_world.domain.world_graph.entity.spot_object import SpotObject
        from ai_rpg_world.domain.world_graph.enum.spot_object_type import (
            SpotObjectTypeEnum,
        )
        from ai_rpg_world.domain.world_graph.value_object.spot_object_id import (
            SpotObjectId,
        )

        obj = SpotObject(
            object_id=SpotObjectId.create(1),
            name="名前だけ紛らわしい物",
            description="手番を記録する操作を持たない。",
            object_type=SpotObjectTypeEnum.OTHER,
            state={"last_harvest_tick": 7},
            interactions=(),
        )

        assert obj.visible_state() == {"last_harvest_tick": 7}
