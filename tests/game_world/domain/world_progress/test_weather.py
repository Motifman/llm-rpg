from __future__ import annotations

from ai_rpg_world.game_world.domain.declaration.time_and_weather import (
    ChangesEvery,
    NoChange,
    NoWeather,
    WeatherDeclaration,
    WeatherState,
    WeatherType,
)
from ai_rpg_world.game_world.domain.value_object import Ticks, WorldId, WorldTick
from ai_rpg_world.game_world.domain.world_progress import Weather, WeatherChangedEvent
from tests.game_world.support.memento_for_tests import rebuilt_from_memento
from tests.game_world.support.world_design_for_tests import CLEAR_TURNS_CLOUDY_ONE_IN_FOUR
from tests.game_world.support.world_in_memory import FractionsInOrder

_WORLD = WorldId("island")


def _declaration(initial: WeatherType) -> WeatherDeclaration:
    return WeatherDeclaration(initial=initial, changes=NoChange(), obscuring=frozenset())


class TestWeatherAtStart:
    """Weather.at_start が、天候を宣言した世界にだけ始まりの天候を作ることを保証する。"""

    def test_declared_weather_starts_one_weather_at_its_initial(self) -> None:
        """initial が雪の宣言からは、雪から始まる天候が 1 つできる。"""
        (weather,) = Weather.at_start(_WORLD, _declaration(WeatherType.SNOW))

        assert weather.current() == WeatherState(WeatherType.SNOW)

    def test_no_weather_starts_nothing(self) -> None:
        """天候を宣言しない世界 (NoWeather) では、天候の集約を作らない。"""
        assert Weather.at_start(_WORLD, NoWeather()) == ()


class TestWeatherFromDeclaration:
    """Weather.from_declaration が、天候の宣言の initial から始まる天候を作ることを保証する。"""

    def test_starts_with_declared_initial_weather(self) -> None:
        """initial が霧の宣言から作った天候は、霧から始まる。"""
        weather = Weather.from_declaration(_WORLD, _declaration(WeatherType.FOG))

        assert weather.current() == WeatherState(WeatherType.FOG)
        assert weather.world_id == _WORLD

    def test_creating_records_no_event(self) -> None:
        """作っただけでは、イベントをためない。"""
        assert Weather.from_declaration(_WORLD, _declaration(WeatherType.FOG)).get_events() == []


class TestWeatherChange:
    """Weather.change が天候を書き換え、変わったときだけ前後の天候を持つイベントをためることを保証する。"""

    def test_change_replaces_current_weather(self) -> None:
        """晴れから雨へ change すると、current は雨になる。"""
        weather = Weather.from_declaration(_WORLD, _declaration(WeatherType.CLEAR))

        weather.change(WeatherState(WeatherType.RAIN))

        assert weather.current() == WeatherState(WeatherType.RAIN)

    def test_change_records_event_with_before_and_after(self) -> None:
        """晴れから雨への change は、世界と、変わる前の晴れと後の雨を持つ WeatherChangedEvent をためる。"""
        weather = Weather.from_declaration(_WORLD, _declaration(WeatherType.CLEAR))

        weather.change(WeatherState(WeatherType.RAIN))

        [event] = weather.get_events()
        assert isinstance(event, WeatherChangedEvent)
        assert (event.world_id, event.before, event.after) == (
            _WORLD,
            WeatherState(WeatherType.CLEAR),
            WeatherState(WeatherType.RAIN),
        )

    def test_change_to_same_weather_records_no_event(self) -> None:
        """今と同じ晴れへの change は、状態が変わらないので何もせず、イベントもためない。"""
        weather = Weather.from_declaration(_WORLD, _declaration(WeatherType.CLEAR))

        weather.change(WeatherState(WeatherType.CLEAR))

        assert weather.current() == WeatherState(WeatherType.CLEAR)
        assert weather.get_events() == []


class TestWeatherMemento:
    """Weather を memento から作り直すと、今の天候が元と同じになり、イベントは出ないことを保証する。"""

    def test_rebuilt_weather_is_the_same(self) -> None:
        """霧から雨に変わった天候を作り直すと、雨のまま。"""
        weather = Weather.from_declaration(_WORLD, _declaration(WeatherType.FOG))
        weather.change(WeatherState(WeatherType.RAIN))

        rebuilt = rebuilt_from_memento(weather)

        assert rebuilt.memento() == weather.memento()
        assert rebuilt.current() == WeatherState(WeatherType.RAIN)
        assert rebuilt.world_id == _WORLD

    def test_rebuilding_records_no_event(self) -> None:
        """変わったあとの memento から作り直しても、作り直したものはイベントをためていない。"""
        weather = Weather.from_declaration(_WORLD, _declaration(WeatherType.FOG))
        weather.change(WeatherState(WeatherType.RAIN))

        assert rebuilt_from_memento(weather).get_events() == []


class TestWeatherPassTime:
    """Weather.pass_time が、宣言の weather_after が選んだ天候へ変わることを保証する。"""

    def test_changes_to_the_weather_the_declaration_picks(self) -> None:
        """1 tick ごとに変わる宣言で、晴れから 0.8 を引くと曇りに変わり、WeatherChangedEvent が 1 つたまる。"""
        declared = WeatherDeclaration(
            initial=WeatherType.CLEAR,
            changes=ChangesEvery(Ticks(1), CLEAR_TURNS_CLOUDY_ONE_IN_FOUR),
            obscuring=frozenset(),
        )
        weather = Weather.from_declaration(_WORLD, declared)

        weather.pass_time(WorldTick(1), declared, FractionsInOrder((0.8,)))

        assert weather.current() == WeatherState(WeatherType.CLOUDY)
        [event] = weather.get_events()
        assert isinstance(event, WeatherChangedEvent)
        assert (event.before, event.after) == (WeatherState(WeatherType.CLEAR), WeatherState(WeatherType.CLOUDY))

    def test_unchanged_weather_records_nothing(self) -> None:
        """NoChange の宣言では、時間が過ぎても天候は変わらず、イベントもたまらない。"""
        declared = _declaration(WeatherType.FOG)
        weather = Weather.from_declaration(_WORLD, declared)

        weather.pass_time(WorldTick(5), declared, FractionsInOrder(()))

        assert weather.current() == WeatherState(WeatherType.FOG)
        assert weather.get_events() == []
