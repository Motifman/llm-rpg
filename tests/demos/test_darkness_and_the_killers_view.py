"""暗くて見えないことを明示し、殺した本人に死体発見を出さない。

## どちらも実 run 010 で出た

**暗い部屋でオブジェクトの節が丸ごと消えていた。** ハギは機関室で発電機を
見つけられず、こう推測して手番を溶かした。

    「照明が落ちてるから、もっと調べないと見つからないのか」

これは**このリポジトリが既に潰した形**。同席者とモンスターの節は #283 後続で
「居なければその旨を明示する」に直してある。オブジェクトだけ漏れていた。
しかもここでは **「何も無い」と「暗くて見えない」という別の事実が同じ沈黙に
潰れていた**。

**死体発見の観測が、殺した本人にだけ届いていた。** 加害者は現場に残るので
当然そうなる。run 010 では 3 人殺されて発見が 3 回出たが、3 回とも殺した
本人にしか届かなかった。文面としても「自分が作った死体を見つけた」は
成立していない。
"""

from __future__ import annotations


class TestDarkRoomsSaySo:
    """暗くて見えないことを、黙らずに書く。"""

    def test_an_empty_lit_room_says_it_is_empty(self) -> None:
        """明るくて何も無い部屋は、そう書く。

        「何も無い」と「見えない」は**別の事実**。同じ沈黙に潰さない。

        station_drill には「明るくて空の部屋」が無いので、分岐だけを直接
        見る。暗い側は上の 2 件が実際の世界で確かめている。
        """
        from unittest.mock import MagicMock

        from ai_rpg_world.application.llm.services.spot_graph_ui_context_builder import (  # noqa: E501
            SpotGraphUiContextBuilder,
        )

        lines: list[str] = []
        snap = MagicMock(objects=(), atmosphere=MagicMock(lighting="BRIGHT"))
        SpotGraphUiContextBuilder()._build_object_section(snap, MagicMock(), MagicMock(), lines)

        assert lines == ["オブジェクト: (ここには何も無い)"]

    def test_a_room_with_no_atmosphere_is_not_called_dark(self) -> None:
        """明るさの宣言が無い世界を「暗い」と言わない。

        判定材料が無いのに暗いと書くと、灯りを探しに行かせることになる。
        """
        from unittest.mock import MagicMock

        from ai_rpg_world.application.llm.services.spot_graph_ui_context_builder import (  # noqa: E501
            SpotGraphUiContextBuilder,
        )

        lines: list[str] = []
        SpotGraphUiContextBuilder()._build_object_section(
            MagicMock(objects=(), atmosphere=None), MagicMock(), MagicMock(), lines
        )

        assert "暗くて" not in lines[0]
