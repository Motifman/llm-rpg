"""LLM が連続で落ちはじめた run は、自分で止まる。

供物競争 140 tick run は t47 で OpenRouter のクレジットが尽き、**以降 94 tick を
誰も行動せずに走り切った**。`make experiment` は exit 0、report.md は「140 tick
完走・全員 18〜20 行動」と書いた。呼び出しの半分が落ちたことは、trace を自分で
数えるまで見えなかった。

既存の砦 (`_classify_llm_run_health`) は **成功が 0 件のとき**しか働かない。この run
は前半に 76 件成功していたので通過した。履歴の壊れた run 3 本のうち、既存の砦が
捕まえるのは認証ミス (成功率 0%) の 1 本だけである。

停止の判断は**サーバが名乗る理由ではなく、retry を尽くしたあとの「治らなさ」**で
行う。判定そのものは `LlmFailureStreakMonitor` の試験が見る。ここが見るのは
**実走経路の配線** — 呼び出しの結末が runtime に届き、runtime が止まれと答えるか。
"""

from __future__ import annotations

import pytest

from ai_rpg_world.application.llm.wiring.resolved_runtime_config import (
    ResolvedLlmRuntimeConfig,
)


class TestTheThresholdIsAnExperimentCondition:
    """停止の閾値が、実験条件として profile から動かせる。"""

    def test_the_default_is_eight(self) -> None:
        """既定は 8。健全な run の最長 (4) と壊れた run の最短 (35) の間。"""
        config = ResolvedLlmRuntimeConfig.from_mapping({})

        assert config.llm_failure_streak_abort == 8

    def test_a_profile_can_change_it(self) -> None:
        """profile の `LLM_FAILURE_STREAK_ABORT` が解決値に反映される。"""
        config = ResolvedLlmRuntimeConfig.from_mapping({"LLM_FAILURE_STREAK_ABORT": "20"})

        assert config.llm_failure_streak_abort == 20

    def test_a_negative_threshold_is_rejected_at_startup(self) -> None:
        """負の閾値は設定の解決時に落ちる (壊れた条件で run を始めない)。"""
        with pytest.raises(ValueError):
            ResolvedLlmRuntimeConfig.from_mapping({"LLM_FAILURE_STREAK_ABORT": "-1"})
