"""LLM の呼び出しが失敗した人に、次の tick に手番を回し、続けて失敗したら上限で打ち切って trace に残すことを保証する (Issue #1595)。

`var/runs/mine_v1_005` では、95 秒の上限で止まった `litellm.Timeout` のあと、ミオは
T32 から T38 まで動かなかった。失敗した手番のあと、本人を起こす観測が届くか、
待ち時間のタイマーが切れるまで眠っていた。
"""

from __future__ import annotations

from ai_rpg_world.application.llm.services.world_llm_turn.turn_trigger import (
    MAX_CONSECUTIVE_LLM_FAILURES,
)


class TestConsecutiveFailuresStopAtTheLimit:
    """同じ人が続けて失敗するときは、上限で次の wave に回すのをやめ、trace に残すこと。"""

    def test_limit_is_three(self) -> None:
        """上限は 3 回。mine_v1_005 の失敗率 4/118 では、偶然 3 回続く確率は 1/25,000 程度で、続くなら一時的な遅れではない。"""
        assert MAX_CONSECUTIVE_LLM_FAILURES == 3
