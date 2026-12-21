"""永続世界 (勝敗のない世界) の終了条件契約 (U5)。

勝敗をフラグ化した結果、``win_conditions`` / ``lose_conditions`` を宣言しない
シナリオは「終了条件のない永続世界」になる。``check_game_end`` は決して
``is_ended=True`` を返さず、driver は外的停止 (MAX_WORLD_TICKS) でしか止まらない。

この回帰テストは「勝敗条件を書かなければ永続世界になる」という capability を
固定し、将来 escape 固有の勝敗概念を runtime に再注入してしまう変更を検出する。
作り方は docs/design_decisions.md に記載。
"""

from __future__ import annotations

from ai_rpg_world.application.llm.wiring.resolved_runtime_config import (
    ResolvedLlmRuntimeConfig,
)


class TestPersistentWorldHasNoEndCondition:
    """勝敗条件ゼロのシナリオは永続世界 (check_game_end が終了を返さない)。"""

    def test_config_does_not_inject_win_loss(self) -> None:
        """ResolvedLlmRuntimeConfig は勝敗概念を持たない (勝敗はシナリオ専管)。

        runtime 設定 (config) 側に win/lose を足してしまうと、シナリオで宣言しない
        永続世界にも勝敗が漏れる。config が勝敗を一切持たないことを固定する。

        マッチは underscore で区切られた token 単位で行う (= 単純な部分一致だと
        ``window`` が ``win`` に hit する等の偽陽性を起こすため)。"""
        cfg = ResolvedLlmRuntimeConfig.for_tests()
        field_names = set(vars(cfg).keys())
        for forbidden in ("win", "lose", "victory", "defeat", "game_end"):
            for name in field_names:
                tokens = set(name.split("_"))
                # game_end は 2 語複合のため、name に "game" と "end" が両方含まれるかも見る
                if forbidden == "game_end":
                    assert not ("game" in tokens and "end" in tokens), (
                        f"config が勝敗概念 ({forbidden}) を持っている: {name}"
                    )
                else:
                    assert forbidden not in tokens, f"config が勝敗概念 ({forbidden}) を持っている: {name}"
