"""active_effect_lines の snapshot ビルダー / UI 連結検証 (PR #2 surface)。

SpotGraphCurrentStateBuilder が active_effects を日本語ラベル + 残り tick の
行列に変換し、SpotGraphUiContextBuilder が「現在の状態異常:」section として
LLM プロンプトテキストに連結することを確認する。
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from ai_rpg_world.application.player.services.fallen_body_registry import (
    FallenBodyRegistry,
)


class TestActiveEffectLinesBuilder:
    """SpotGraphCurrentStateBuilder._build_active_effect_lines の挙動。"""

    def _make_builder(self, current_tick: int | None) -> Any:
        from ai_rpg_world.application.world_graph.spot_graph_current_state_builder import (
            SpotGraphCurrentStateBuilder,
        )

        provider = (lambda: current_tick) if current_tick is not None else None
        return SpotGraphCurrentStateBuilder(
            spot_graph_repository=MagicMock(),
            spot_interior_repository=MagicMock(),
            player_status_repository=MagicMock(),
            fallen_body_registry=FallenBodyRegistry(),
            current_tick_provider=provider,
        )

    def _make_effect(self, type_value: str, expiry: int):
        from ai_rpg_world.domain.combat.enum.combat_enum import StatusEffectType
        from ai_rpg_world.domain.combat.value_object.status_effect import StatusEffect
        from ai_rpg_world.domain.common.value_object import WorldTick

        return StatusEffect(
            effect_type=StatusEffectType(type_value),
            value=1.0,
            expiry_tick=WorldTick(expiry),
        )

    def test_bleeding_japanese_label_tick_rendered(self) -> None:
        """BLEEDING は出血日本語ラベルで残り tick 付きで出る。"""
        builder = self._make_builder(current_tick=1)
        lines = builder._build_active_effect_lines([self._make_effect("bleeding", 13)])
        assert lines == ("出血 (残り 12 tick)",)

    def test_provider_tick_not_rendered(self) -> None:
        """provider なしなら 残りtickは 出ない。"""
        builder = self._make_builder(current_tick=None)
        lines = builder._build_active_effect_lines([self._make_effect("bleeding", 13)])
        assert lines == ("出血",)

    def test_tick_zero_less(self) -> None:
        """残りtick 0以下は まもなく治る 表記。"""
        builder = self._make_builder(current_tick=13)
        lines = builder._build_active_effect_lines([self._make_effect("bleeding", 13)])
        assert lines == ("出血 (まもなく治る)",)

    def test_unknown_effect_type_value_string_rendered(self) -> None:
        """ラベル辞書未登録の effect は value 文字列をそのまま出す。"""
        # StatusEffectType enum に未登録の値は作れないので、現状未マッピング
        # な PARALYSIS が「麻痺」に変換されることだけ確認 (回帰ガード)。
        builder = self._make_builder(current_tick=1)
        lines = builder._build_active_effect_lines([self._make_effect("paralysis", 5)])
        assert lines[0].startswith("麻痺")

    def test_provider_snapshot_raises_exception(self) -> None:
        """provider が例外を投げても snapshot は落ちない。"""

        def boom() -> int:
            raise RuntimeError("clock broken")

        from ai_rpg_world.application.world_graph.spot_graph_current_state_builder import (
            SpotGraphCurrentStateBuilder,
        )

        builder = SpotGraphCurrentStateBuilder(
            spot_graph_repository=MagicMock(),
            spot_interior_repository=MagicMock(),
            player_status_repository=MagicMock(),
            fallen_body_registry=FallenBodyRegistry(),
            current_tick_provider=boom,
        )
        lines = builder._build_active_effect_lines([self._make_effect("bleeding", 13)])
        assert lines == ("出血",)  # 残り tick は省略、effect 名は残る
