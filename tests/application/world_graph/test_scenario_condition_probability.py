"""PROBABILITY の条件が、確率の書き忘れと 0〜1 の外の値を断ることを保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.domain.world_graph.value_object.scenario_event_condition import (
    ScenarioEventCondition,
    ScenarioEventConditionValidationException,
)


class TestProbabilityValidation:
    """domain レベルのバリデーション (probability の不在 / 範囲外)。"""

    def test_probability_missing_probability(self) -> None:
        """probability 欠落で PROBABILITY は構築できない。"""
        with pytest.raises(ScenarioEventConditionValidationException):
            ScenarioEventCondition(condition_type="PROBABILITY")

    def test_rejects_probability(self) -> None:
        """probability が範囲外なら弾く。"""
        with pytest.raises(ScenarioEventConditionValidationException):
            ScenarioEventCondition(condition_type="PROBABILITY", probability=1.5)
        with pytest.raises(ScenarioEventConditionValidationException):
            ScenarioEventCondition(condition_type="PROBABILITY", probability=-0.1)

    def test_probability_2(self) -> None:
        """範囲内の probability は受理される。"""
        c0 = ScenarioEventCondition(condition_type="PROBABILITY", probability=0.0)
        c1 = ScenarioEventCondition(condition_type="PROBABILITY", probability=1.0)
        assert c0.probability == 0.0
        assert c1.probability == 1.0
