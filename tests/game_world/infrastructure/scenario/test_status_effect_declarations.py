from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.game_world.domain.declaration.status_effect_declaration import StatusEffectDeclaration
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import Damage, DisplayName, StatusEffectType
from tests.game_world.infrastructure.scenario.test_scenario_loader import _LIFT_LANDING, _flaws, _load, _mine

_VENOM = """status_effects:
  venom:
    name: 毒
    damage_per_tick: 2
    feels: 体が熱く、吐き気がする。
    began_text: 体の奥から熱がこみ上げてきた。
    ended_text: 熱が引いた。
"""
_WITH_NEEDLE = _LIFT_LANDING.replace(
    "happenings:\n",
    """happenings:
  needle_pricks:
    condition: { flag_is_raised: generator_running }
    once: true
    effect:
      for_everyone:
        people: { where: { all_of: [] } }
        effect: { add_status_effect: { who: each_person, status_effect: poison, ticks: 10 } }
""",
)


class TestReadingStatusEffects:
    """load_scenario が status_effects を宣言として設計図に入れ、直すべき所を書いた場所で言って断ることを保証する。"""

    def test_venom_carries_what_is_written_for_it(self, tmp_path: Path) -> None:
        """毒は、名前、毎 tick の痛手 2、感じている文、始まりと終わりの文を持つ状態として引ける。"""
        design = _load(tmp_path, _LIFT_LANDING + _VENOM).design

        assert design.nouns.status_effect_of(StatusEffectType("venom")) == StatusEffectDeclaration(
            status_effect_type=StatusEffectType("venom"),
            name=DisplayName("毒"),
            damage_per_tick=Damage(2),
            feels=TextWithUnassignedPeople("体が熱く、吐き気がする。"),
            began_text=TextWithUnassignedPeople("体の奥から熱がこみ上げてきた。"),
            ended_text=TextWithUnassignedPeople("熱が引いた。"),
        )

    def test_effect_pointing_at_an_undeclared_kind_stops_the_loading(self, tmp_path: Path) -> None:
        """宣言に無い poison を付ける出来事は、その欄の場所と名前を言って断られる。"""
        (flaw,) = _flaws(tmp_path, _WITH_NEEDLE + _VENOM)

        assert flaw.location == _mine(
            "happening", "needle_pricks", "effect.for_everyone.effect.add_status_effect.status_effect"
        )
        assert "'poison' is not declared" in flaw.reason

    @pytest.mark.parametrize(
        ("old", "new", "field"),
        [
            ("damage_per_tick: 2", "damage_per_tick: 0", "damage_per_tick"),
            ("    feels: 体が熱く、吐き気がする。\n", "", "feels"),
            ("熱が引いた。", '"{actor}の熱が引いた。"', ""),
            ("体が熱く、吐き気がする。", '""', ""),
            ("体の奥から熱がこみ上げてきた。", '""', ""),
            ("熱が引いた。", '" "', ""),
        ],
        ids=["no_damage", "no_feels", "names_a_person", "blank_feels", "blank_began_text", "ended_text_of_spaces"],
    )
    def test_unusable_declaration_is_refused(self, tmp_path: Path, old: str, new: str, field: str) -> None:
        """毎 tick の痛手が 0、感じている文が無い、終わりの文に人の穴がある、3 つの文のどれかが空か空白だけの宣言は、venom の場所で断られる。"""
        assert old in _VENOM
        (flaw,) = _flaws(tmp_path, _LIFT_LANDING + _VENOM.replace(old, new, 1))

        assert flaw.location == _mine("status_effect", "venom", field)

    def test_two_kinds_named_alike_are_refused(self, tmp_path: Path) -> None:
        """同じ名前「毒」の状態が 2 つあると、後に書いたほうの name で断られる。"""
        twice = _VENOM + _VENOM.replace("status_effects:\n", "").replace("venom:", "spore:")

        (flaw,) = _flaws(tmp_path, _LIFT_LANDING + twice)

        assert flaw.location == _mine("status_effect", "spore", "name")
