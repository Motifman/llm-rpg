"""条件を渡さずに InteractionNotAllowedException を投げても、条件が無いことが分かる形で届くことを保証する。"""

from __future__ import annotations


class TestTheExceptionCarriesTheCondition:
    """InteractionNotAllowedException が、落ちた条件を持つか持たないかを表す。"""

    def test_a_bare_raise_still_works(self) -> None:
        """条件を渡さずに投げると、文はそのまま読め、failed_condition は None になる。"""
        from ai_rpg_world.domain.world_graph.exception.spot_graph_exception import (
            InteractionNotAllowedException,
        )

        exc = InteractionNotAllowedException("その道具を持っていない。")

        assert str(exc) == "その道具を持っていない。"
        assert exc.failed_condition is None
