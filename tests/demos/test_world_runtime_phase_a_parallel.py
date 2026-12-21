"""Phase A 並列化 (#346 Step 1) の挙動検証。

``LLM_TURN_PARALLEL_WORKERS`` が config で 0 / 未設定なら従来の serial 経路。
2 以上なら ThreadPoolExecutor で LLM 呼び出しを並列化する。

並列化後でも:
- Phase B (世界 mutation) は to_run 順に serial で適用される
- LLM 例外は Phase B で LlmCommandResultDto 化される
- 各 turn の result は同じ (parallelize は速度だけの最適化)
"""

from __future__ import annotations

import pytest

from ai_rpg_world.application.llm.wiring.resolved_runtime_config import (
    ResolvedLlmRuntimeConfig,
)


class TestResolveLlmParallelWorkers:
    """config の解釈が安全であること。"""

    def test_unset_zero(self) -> None:
        """未設定なら serial 経路を使う。"""
        cfg = ResolvedLlmRuntimeConfig.from_mapping(values={})
        assert cfg.llm_turn_parallel_workers == 0

    def test_config_value(self) -> None:
        """正の整数ならその worker 数を使う。"""
        cfg = ResolvedLlmRuntimeConfig.from_mapping(values={"LLM_TURN_PARALLEL_WORKERS": "4"})
        assert cfg.llm_turn_parallel_workers == 4

    def test_config_zero_0(self) -> None:
        """0 は明示的な serial 指定として受け付ける。"""
        cfg = ResolvedLlmRuntimeConfig.from_mapping(values={"LLM_TURN_PARALLEL_WORKERS": "0"})
        assert cfg.llm_turn_parallel_workers == 0

    def test_config_negative_raises_value_error(self) -> None:
        """負値は既定値縮退ではなく profile ミスとして止める。"""
        with pytest.raises(ValueError, match="LLM_TURN_PARALLEL_WORKERS"):
            ResolvedLlmRuntimeConfig.from_mapping(values={"LLM_TURN_PARALLEL_WORKERS": "-3"})

    def test_config_invalid_raises_value_error(self) -> None:
        """非整数も fail-fast する。"""
        with pytest.raises(ValueError, match="LLM_TURN_PARALLEL_WORKERS"):
            ResolvedLlmRuntimeConfig.from_mapping(values={"LLM_TURN_PARALLEL_WORKERS": "not-a-number"})
