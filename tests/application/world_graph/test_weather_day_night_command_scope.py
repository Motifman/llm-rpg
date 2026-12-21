"""天候と昼夜のstageが、確定区間が未配線のときに、依存先へ触れる前に実行を断ることを保証する。"""

import pytest

from ai_rpg_world.application.world_graph.spot_graph_day_night_stage_service import (
    SpotGraphDayNightStageService,
)
from ai_rpg_world.application.world_graph.spot_graph_environment_stage_service import (
    SpotGraphEnvironmentStageService,
)
from ai_rpg_world.domain.common.value_object import WorldTick
from ai_rpg_world.domain.world_graph.value_object.day_night_cycle_def import (
    DayNightCycleDef,
)
from ai_rpg_world.domain.world_graph.value_object.day_night_phase_def import (
    DayNightPhaseDef,
)


def _day_night_cycle() -> DayNightCycleDef:
    return DayNightCycleDef(
        ticks_per_day=4,
        starting_tick_in_day=0,
        phases=(
            DayNightPhaseDef(
                name="day",
                start_ratio=0.0,
                display_text="昼",
                ambient_light=1.0,
                is_dark=False,
            ),
            DayNightPhaseDef(
                name="night",
                start_ratio=0.5,
                display_text="夜",
                ambient_light=0.1,
                is_dark=True,
            ),
        ),
    )


def test_weather_due_tick_requires_scope_before_reading_state() -> None:
    """更新対象tickでは天候stateへ触れる前に未配線を拒否する。"""
    stage = SpotGraphEnvironmentStageService(
        weather_state_provider=lambda: (_ for _ in ()).throw(AssertionError("weather state must not be read")),
        weather_state_setter=lambda _state: (_ for _ in ()).throw(AssertionError("weather state must not be written")),
        update_interval_ticks=2,
    )

    with pytest.raises(RuntimeError, match="weather command scope が未配線です"):
        stage.run(WorldTick(2))


def test_weather_non_due_tick_is_noop_without_scope() -> None:
    """更新対象外tickはscope未配線でもstateへ触れず何もしない。"""
    stage = SpotGraphEnvironmentStageService(
        weather_state_provider=lambda: (_ for _ in ()).throw(AssertionError("weather state must not be read")),
        weather_state_setter=lambda _state: (_ for _ in ()).throw(AssertionError("weather state must not be written")),
        update_interval_ticks=2,
    )

    stage.run(WorldTick(1))


def test_day_night_tick_requires_scope_before_updating_phase() -> None:
    """昼夜更新は現在フェーズを変える前にscope未配線を拒否する。"""
    stage = SpotGraphDayNightStageService(_day_night_cycle())

    with pytest.raises(RuntimeError, match="day/night command scope が未配線です"):
        stage.run(WorldTick(2))

    assert stage.current_time_of_day().phase_name == "day"
