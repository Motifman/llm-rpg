from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.condition.random_source import RandomSource
from ai_rpg_world.game_world.domain.declaration.time_and_weather.changes_every import ChangesEvery, NoChange
from ai_rpg_world.game_world.domain.declaration.time_and_weather.weather_state import WeatherState
from ai_rpg_world.game_world.domain.declaration.time_and_weather.weather_type import WeatherType
from ai_rpg_world.game_world.domain.value_object import Probability, WorldTick

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates


@final
@dataclass(frozen=True)
class WeatherDeclaration:
    initial: WeatherType
    changes: NoChange | ChangesEvery
    obscuring: frozenset[WeatherType]

    def is_declared(self) -> bool:
        return True

    def initial_state(self) -> WeatherState:
        return WeatherState(self.initial)

    def next_after(self, current: WeatherState, roll: Probability) -> WeatherState:
        return WeatherState(self.changes.next_after(current.type, roll))

    def weather_after(self, now: WorldTick, current: WeatherState, random: RandomSource) -> WeatherState:
        return WeatherState(self.changes.weather_at(now, current.type, random))

    def pass_time_in(self, world: WorldAggregates, now: WorldTick, random: RandomSource) -> None:
        world.weather().pass_time(now, self, random)

    def obscures_sight(self, state: WeatherState) -> bool:
        return state.type in self.obscuring
