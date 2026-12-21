"""物の状態のうち、時間を記録した key が、見える状態に出ないことを保証する。"""

from __future__ import annotations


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
