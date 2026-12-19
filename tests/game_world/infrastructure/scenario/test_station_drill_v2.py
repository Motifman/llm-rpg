from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.game_world.domain.value_object import OutcomeId, PersonId, SpotId, WorldTick
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario, load_scenario

_STATION_DRILL = Path(__file__).parents[4] / "data" / "scenarios" / "station_drill_v2.yaml"
_OUTCOMES = (
    "checks_completed",
    "checks_not_stopped",
    "impostors_gone",
    "crew_outnumbered",
    "crew_brought_down",
    "ejected",
    "fuel_lost_by_crew",
    "fuel_frozen_by_impostors",
)
_EVERYONE = ("mori", "sena", "kuze", "aoi", "hagi", "yura", "jin", "saki")


@pytest.fixture(scope="module")
def station_drill() -> LoadedScenario:
    return load_scenario(_STATION_DRILL)


class TestStationDrillLoads:
    """観測所の点検の新しい形式 (station_drill_v2.yaml) が、読み込みにそのまま通ることを保証する (#2469)。"""

    def test_only_warning_is_the_strike_reading_the_target_side(self, station_drill: LoadedScenario) -> None:
        """読み込むと、残る DesignWarning は「人を襲う」が相手の立場を読むことの 1 つだけになる (DesignFlaw があれば読み込み自体が落ちる)。

        襲えるのはインポスターだけで、インポスターは相方を知っているので、相手の立場を読んでも本人の知らないことは漏れない。
        """
        assert [(warning.location.name, warning.location.field) for warning in station_drill.warnings] == [
            ("strike_down", "precondition")
        ]

    def test_all_eight_start_in_the_hall_with_a_persona_and_a_briefing(self, station_drill: LoadedScenario) -> None:
        """8 人とも集会室から始まり、全員が人柄と、入るときに渡す文を持つ。"""
        starts = {person.person: person.spawn_spot.spot_id for person in station_drill.design.initial_world().people}

        assert starts == {PersonId(person): SpotId("hall") for person in _EVERYONE}
        assert set(station_drill.beings) == set(starts)
        assert set(station_drill.briefings) == set(starts)

    def test_each_keeper_is_told_who_the_partner_is(self, station_drill: LoadedScenario) -> None:
        """インポスターのクゼとジンの known_facts には、相方の名前が書かれている。"""
        facts = station_drill.briefings

        assert "相方はジン" in facts[PersonId("kuze")].known_facts.text
        assert "相方はクゼ" in facts[PersonId("jin")].known_facts.text

    def test_every_outcome_announcement_names_the_person(self, station_drill: LoadedScenario) -> None:
        """どの結末の知らせも、本人を {each_person} で指していて、本人へ向けて組み立てると例外にならない (組み立ては人の穴と渡す人が揃わないと止まる)。"""
        nouns = station_drill.design.nouns
        for name in _OUTCOMES:
            nouns.outcome_of(OutcomeId(name)).announcement_to(PersonId("mori"), WorldTick(0))
