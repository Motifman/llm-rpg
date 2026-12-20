from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.declaration.time_and_weather.weather_type import WeatherType
from ai_rpg_world.game_world.domain.exception.time_and_weather_exception import (
    NoNextWeatherDeclaredException,
    WeatherTransitionDuplicatedException,
)
from ai_rpg_world.game_world.domain.value_object import Probability
from ai_rpg_world.game_world.domain.value_object._checks import require_int_at_least


@final
@dataclass(frozen=True)
class WeightedWeather:
    weather: WeatherType
    weight: int

    def __post_init__(self) -> None:
        require_int_at_least("WeightedWeather.weight", self.weight, 1)


@final
@dataclass(frozen=True)
class NextWeatherOdds:
    current: WeatherType
    candidates: tuple[WeightedWeather, ...]

    def __post_init__(self) -> None:
        if not self.candidates:
            raise NoNextWeatherDeclaredException(f"{self.current} has no next weather")
        weathers = [candidate.weather for candidate in self.candidates]
        if len(set(weathers)) != len(weathers):
            raise WeatherTransitionDuplicatedException(f"{self.current} lists a next weather twice: {weathers}")

    def pick(self, roll: Probability) -> WeatherType:
        threshold = roll.value * sum(candidate.weight for candidate in self.candidates)
        cumulative = 0
        for candidate in self.candidates:
            cumulative += candidate.weight
            if threshold < cumulative:
                return candidate.weather
        return self.candidates[-1].weather


@final
@dataclass(frozen=True)
class WeatherTransitions:
    odds: tuple[NextWeatherOdds, ...]

    def __post_init__(self) -> None:
        currents = [odds.current for odds in self.odds]
        if len(set(currents)) != len(currents):
            raise WeatherTransitionDuplicatedException(f"a weather has two odds: {currents}")

    def next_after(self, current: WeatherType, roll: Probability) -> WeatherType:
        for odds in self.odds:
            if odds.current == current:
                return odds.pick(roll)
        return current
