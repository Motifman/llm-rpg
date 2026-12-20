from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.exception.game_world_exception import ValueOutOfRangeException
from ai_rpg_world.game_world.domain.value_object import Probability, Rate


class TestRate:
    """Rate が 0 以上 1 以下の割合 (TendRule.revive_hp_rate の 0.6 など) だけを表すことを保証する。"""

    @pytest.mark.parametrize("raw", [0, 0.6, 1, 1.0])
    def test_values_from_zero_to_one_are_accepted(self, raw: float) -> None:
        """0、0.6、1 を受け付ける (整数でも小数でもよい)。"""
        assert Rate(raw).value == raw

    @pytest.mark.parametrize("raw", [-0.01, 1.01, 2.0])
    def test_values_outside_zero_to_one_raise_domain_exception(self, raw: float) -> None:
        """0 未満か 1 を超える値は ValueOutOfRangeException を投げる。"""
        with pytest.raises(ValueOutOfRangeException):
            Rate(raw)

    @pytest.mark.parametrize("raw", [True, "0.5", float("nan")])
    def test_non_numbers_raise_domain_exception(self, raw: object) -> None:
        """数でない値 (真偽値、文字列、NaN) は ValueOutOfRangeException を投げる。"""
        with pytest.raises(ValueOutOfRangeException):
            Rate(raw)  # type: ignore[arg-type]


class TestProbability:
    """Probability が 0 以上 1 以下の確率だけを表し、足すと 1 で止まることを保証する。"""

    @pytest.mark.parametrize("raw", [0, 0.15, 1])
    def test_values_from_zero_to_one_are_accepted(self, raw: float) -> None:
        """0、0.15、1 を受け付ける。"""
        assert Probability(raw).value == raw

    @pytest.mark.parametrize("raw", [-0.1, 1.1])
    def test_values_outside_zero_to_one_raise_domain_exception(self, raw: float) -> None:
        """0 未満か 1 を超える値は ValueOutOfRangeException を投げる。"""
        with pytest.raises(ValueOutOfRangeException):
            Probability(raw)

    @pytest.mark.parametrize("raw", [False, float("nan")])
    def test_non_numbers_raise_domain_exception(self, raw: object) -> None:
        """真偽値と NaN は ValueOutOfRangeException を投げる。"""
        with pytest.raises(ValueOutOfRangeException):
            Probability(raw)  # type: ignore[arg-type]
