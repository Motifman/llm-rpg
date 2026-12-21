"""襲撃は一つのまま、目撃文だけを部屋の明るさで分ける。

暗がりでしか襲えない従来ルールでは、ランタンを持つ本人が同室を薄暗く
するだけで襲撃を受けなくなっていた。一方、襲撃の観測は明るさに関係なく
``ACTOR_ONLY`` で、同席者にも加害者が見えなかった。

ここでは行為を明暗で二つに割らない。「明るければ誰の仕業か分かる」、
「暗ければ何かが起きたことだけ分かる」を同じ ``strike_down`` の観測文で
表現する。
"""

from __future__ import annotations

from pathlib import Path

from ai_rpg_world.infrastructure.scenario.scenario_loader import ScenarioLoader

_SCENARIO = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "station_drill.json"


class TestAVisibleAttackIsWitnessed:
    """暗がりでない場所の襲撃は、同席者に加害者名つきで届く。"""

    def test_the_target_message_is_anonymous_without_claiming_darkness(self) -> None:
        """被害者本人向けの文は加害者を伏せ、明所でも成り立つ事実だけを伝える。"""
        scenario = ScenarioLoader().load_from_file(_SCENARIO)
        attack = next(
            interaction for interaction in scenario.player_interactions if interaction.action_name == "strike_down"
        )

        assert attack.target_observation_message == ("強い衝撃を受けた。誰にやられたのか分からない。")


class TestTheWorldExplainsWhatLightChanges:
    """シナリオ本文が、襲撃と灯りの実際の規則に一致する。"""

    def test_lantern_authoring_text_matches_the_rule(self) -> None:
        """prompt に未露出の item 説明も、作者向け宣言として実態と一致する。"""
        scenario = ScenarioLoader().load_from_file(_SCENARIO)
        lantern = next(item for item in scenario.item_spec_definitions if item.string_id == "lantern")

        assert "持っている人が居る場所は、暗がりではなくなる" not in lantern.description
        assert "誰の仕業か見て取れる" in lantern.description
