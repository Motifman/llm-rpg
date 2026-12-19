from __future__ import annotations

from collections.abc import Iterable
from itertools import pairwise
from pathlib import Path

import pytest

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.trigger import HappeningFired
from ai_rpg_world.game_world.domain.declaration.spot import PassageDeclaration, SpotDeclaration
from ai_rpg_world.game_world.domain.declaration.time_and_weather import DayPhaseName, WeatherDeclaration
from ai_rpg_world.game_world.domain.declaration.time_and_weather.weather_type import WeatherType
from ai_rpg_world.game_world.domain.person import PersonVitals
from ai_rpg_world.game_world.domain.value_object import HitPoints, PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario, load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from tests.game_world.support.world_in_memory import world_in_memory

_ISLAND = Path(__file__).parents[4] / "data" / "scenarios" / "survival_island_v5_coop.yaml"
_CAMP = SpotId("campsite")


@pytest.fixture(scope="module")
def island() -> LoadedScenario:
    return load_scenario(_ISLAND)


def _shortest_ticks(passages: Iterable[PassageDeclaration], start: SpotId) -> dict[SpotId, int]:
    known = list(passages)
    reached = {start: 0}
    for _ in known:
        for passage in known:
            for here, there in (passage.ends, passage.ends[::-1]):
                if here in reached:
                    arrival = reached[here] + passage.travel_ticks.value
                    reached[there] = min(arrival, reached.get(there, arrival))
    return reached


class TestSurvivalIslandMap:
    """無人島の新しい形式 (survival_island_v5_coop.yaml) が読み込め、旧シナリオと同じ広さの地図を持つことを保証する。"""

    def test_loads_without_warnings(self, island: LoadedScenario) -> None:
        """読み込むと DesignFlaw を出さず、書き忘れた知覚の文を埋めた DesignWarning も残らない。"""
        assert island.warnings == ()

    def test_every_spot_is_reachable_and_the_summit_is_nine_ticks_from_the_camp(self, island: LoadedScenario) -> None:
        """場所は 25 か所、道は 33 本。拠点から全部の場所へ行け、山頂まで 9 tick、洞窟の内部まで 7 tick。"""
        spots = {spot.spot_id for spot in island.design.nouns.all_spots()}
        passages = island.design.nouns.all_passages()
        reached = _shortest_ticks(passages, _CAMP)

        assert (len(spots), len(passages)) == (25, 33)
        assert set(reached) == spots
        assert (reached[SpotId("summit")], reached[SpotId("cave_inner")]) == (9, 7)

    def test_four_people_start_on_the_beach(self, island: LoadedScenario) -> None:
        """4 人とも難破船の浜から始まる。"""
        people = island.design.initial_world().people

        assert [person.spawn_spot.spot_id for person in people] == [SpotId("shipwreck_beach")] * 4


_HALF_DAY = 24
_CLEAR, _DOWNPOUR = WeatherType.CLEAR, WeatherType.HEAVY_RAIN


def _weather_each_half_day(island: LoadedScenario, seed: int) -> list[WeatherType]:
    declared = island.design.weather
    assert isinstance(declared, WeatherDeclaration)
    random = SeedableRandomSource(seed)
    current = declared.initial_state()
    seen = [current.type]
    for tick in range(1, 241):
        current = declared.weather_after(WorldTick(tick), current, random)
        if tick % _HALF_DAY == 0:
            seen.append(current.type)
    return seen


class TestSurvivalIslandWeather:
    """無人島の天候が、どのシードでも嵐を 1 回だけ起こし、晴れたあとに大雨が来ることがあることを保証する。"""

    def test_storm_comes_once_and_later_rain_lasts_half_a_day(self, island: LoadedScenario) -> None:
        """30 個のシードで 240 tick 進めると、どれも 曇り・雨・嵐・大雨・晴れ で始まり、嵐は二度と来ず、あとの大雨は半日で晴れる。大雨が来るシードも、来ないシードもある。"""
        runs = [_weather_each_half_day(island, seed) for seed in range(30)]
        later = [run[4:] for run in runs]

        assert {tuple(run[:5]) for run in runs} == {
            (WeatherType.CLOUDY, WeatherType.RAIN, WeatherType.STORM, _DOWNPOUR, _CLEAR)
        }
        assert {weather for run in later for weather in run} == {_CLEAR, _DOWNPOUR}
        assert all(after is _CLEAR for run in later for now, after in pairwise(run) if now is _DOWNPOUR)
        assert 0 < sum(_DOWNPOUR in run for run in later) < len(runs)


def _one_person_at_each_spot(island: LoadedScenario) -> tuple[WorldSession, dict[PersonId, SpotDeclaration]]:
    spots = island.design.nouns.all_spots()
    standing_at = {PersonId(f"at_{spot.spot_id.value}"): spot for spot in spots}
    world = world_in_memory(
        world=WorldId("survival_island"),
        people=tuple(standing_at),
        spots=spots,
        vitals=tuple(PersonVitals.start(person, HitPoints(current=10, maximum=10)) for person in standing_at),
    )
    for person, spot in standing_at.items():
        world.aggregates().whereabouts().place(PersonBody(person), spot)
    return world, standing_at


class TestSkyNewsReachesPeopleOutdoors:
    """無人島の時間帯と天候の知らせが、屋外の場所に立つ人にちょうど届き、屋外の場所の書き忘れも、屋内への誤配も無いことを保証する。"""

    @pytest.mark.parametrize("phase", ["predawn", "morning", "noon", "night"])
    def test_day_phases_reach_exactly_the_people_at_outdoor_spots(self, island: LoadedScenario, phase: str) -> None:
        """場所ごとに 1 人ずつ立たせると、どの時間帯の知らせも、outdoor: true の場所に立つ人だけに届く。"""
        world, standing_at = _one_person_at_each_spot(island)

        addressees = island.design.day_night.phase_named(DayPhaseName(phase)).addressees(world.facts(), WorldTick(0))

        assert addressees == {person for person, spot in standing_at.items() if spot.atmosphere.outdoor}

    @pytest.mark.parametrize(
        "name", ["rain_begins", "storm_nears", "storm_breaks", "storm_passes", "downpour_begins", "sky_clears"]
    )
    def test_weather_news_reaches_exactly_the_people_at_outdoor_spots(self, island: LoadedScenario, name: str) -> None:
        """場所ごとに 1 人ずつ立たせると、雨・嵐・晴れのどの知らせも、outdoor: true の場所に立つ人だけに届く。"""
        world, standing_at = _one_person_at_each_spot(island)
        (news,) = (happening for happening in island.design.happenings() if happening.happening_id.value == name)

        audience = news.notice.reach_before_the_effect(world.facts(), HappeningFired(news)).audience

        assert audience == {person for person, spot in standing_at.items() if spot.atmosphere.outdoor}
