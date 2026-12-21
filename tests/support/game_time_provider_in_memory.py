from ai_rpg_world.application.common.services.game_time_provider import GameTimeProvider
from ai_rpg_world.domain.common.value_object import WorldTick


class InMemoryGameTimeProvider(GameTimeProvider):
    def __init__(self, initial_tick: int = 0) -> None:
        self._current_tick = WorldTick(initial_tick)

    def get_current_tick(self) -> WorldTick:
        return self._current_tick

    def advance_tick(self, amount: int = 1) -> WorldTick:
        self._current_tick = self._current_tick.add_duration(amount)
        return self._current_tick

    def set_current_tick(self, tick: int) -> None:
        self._current_tick = WorldTick(tick)
