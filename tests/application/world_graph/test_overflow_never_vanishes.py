"""持ちきれなかった品は、黙って消えずに行き先へ渡る。

`PlayerInventoryAggregate.acquire_item` は満杯だと**黙って品を捨てる** (溢れ
イベントを出して return する)。そのイベントを publish する経路はどこにも無い
ので、結果メッセージにも観測にも trace にも残らない。

10 経路を個別に直しても、**11 個目を足した人が同じ穴を空ける**。溢れを捕まえる
場所は付与ヘルパー 1 箇所にして、行き先を**必須引数**で受ける。渡し忘れは型
エラーになるので、新しい経路を足す人は書いた瞬間に「溢れをどうするか」を
決めることになる。

品は**入るぶんだけ作る**。作ってから捨てると、`item_repository` に持ち主の
いない instance が残る。
"""

from __future__ import annotations

import inspect

from ai_rpg_world.application.world_graph.spot_inventory_helpers import (
    grant_item_specs_to_inventory,
)


class TestTheSinkCannotBeForgotten:
    """行き先は必須引数で、渡し忘れが型エラーになる。"""

    def test_the_sink_is_a_required_argument(self) -> None:
        """`overflow_sink` に既定値が無い。

        既定値を置くと**渡し忘れが今日と同じ静かな失敗に戻る**。新しい付与
        経路を足した人が、書いた瞬間に「溢れをどうするか」を決めることに
        なる形を、署名そのもので守る。
        """
        parameter = inspect.signature(grant_item_specs_to_inventory).parameters["overflow_sink"]

        assert parameter.default is inspect.Parameter.empty
