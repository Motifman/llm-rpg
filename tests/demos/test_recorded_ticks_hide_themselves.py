"""SpotObject の visible_state から外れるのは、備蓄プールの key だけであることを保証する。"""

from __future__ import annotations


class TestTheEngineOwnedNamesStayHardcoded:
    """visible_state が、名前で外す key と外さない key。"""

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
