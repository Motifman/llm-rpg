"""「ふたつとも持ってけ」が、実際に 2 つ動くことを保証する。

## なぜこの試験が要るか

実 run で、トムが `quantity: 2` を指定し「ふたつとも持ってけ」と言ったのに、
**1 個しか動かなかった**。しかも `give_item_partial_failure: false` で、
**失敗としても記録されていない**。合計 2 個のパンが、両者に気づかれないまま
移動しなかった。飢えている世界で 2 個は大きい。

原因は、`gives` の要素に `quantity` が**存在しなかった**こと。engine は知らない
引数を黙って捨て、1 要素 = 1 個の設計どおりに 1 個動かして成功を返した。
**丸めていたのではなく、最初から見ていなかった。**

つまり **schema が「2 個渡す」を表現できないのに、エージェントは自然にそう書いた**。
言葉の側が正しく、世界の側が追いついていなかった。

## 数が足りないときに黙らない

手元にある数より多く頼まれたら、**渡せるだけ渡して、渡した数を返す**。黙って
成功にすると、頼んだ数と動いた数の差が誰にも見えない。
"""

from __future__ import annotations

import pytest


class TestAnImpossibleCountIsRefused:
    """数として成立しない指定は、引数解決の時点で弾く。"""

    @pytest.mark.parametrize("bad", [0, -1, "2", True])
    def test_it_is_rejected(self, bad) -> None:
        """0 以下・文字列・真偽値は拒否する。

        `bool` は `int` の派生なので、素直に書くと `True` が 1 として通る。
        「パンを True 個渡す」を作らせない。
        """
        from ai_rpg_world.application.llm.services._argument_resolvers.spot_graph_resolver import (  # noqa: E501
            _give_quantity_or_raise,
        )
        from ai_rpg_world.application.llm.services._resolver_helpers import (
            ToolArgumentResolutionException,
        )

        with pytest.raises(ToolArgumentResolutionException):
            _give_quantity_or_raise(bad)

    def test_omitting_it_means_one(self) -> None:
        """省略は 1 と読む (**既定を変えない**)。"""
        from ai_rpg_world.application.llm.services._argument_resolvers.spot_graph_resolver import (  # noqa: E501
            _give_quantity_or_raise,
        )

        assert _give_quantity_or_raise(None) == 1
