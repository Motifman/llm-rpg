from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.being.contract import ObservedTime
from ai_rpg_world.game_world.domain.declaration.time_and_weather.day_and_clock_time import DayAndClockTime
from ai_rpg_world.game_world.domain.exception.game_world_exception import ValueOutOfRangeException

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.time_and_weather.day_night_declaration import (
        DayNightDeclaration,
        NoDayNight,
    )
    from ai_rpg_world.game_world.domain.value_object import WorldTick


@final
@dataclass(frozen=True)
class ClockWording:
    day: str
    late_night: str
    late_night_before_hour: int
    turn: str

    def __post_init__(self) -> None:
        # 書けない書き方を、最初に時刻を書くときではなく、読み込みのときに断る
        _require_names_only(self.day, "day")
        _require_names_only(self.turn, "turn")
        if not 0 <= self.late_night_before_hour <= 24:
            raise ValueOutOfRangeException(
                f"ClockWording.late_night_before_hour must be within 0..24, got {self.late_night_before_hour}"
            )

    def display(self, time: DayAndClockTime) -> str:
        late_night = self.late_night if time.hour < self.late_night_before_hour else ""
        return f"{self.day.format(day=time.day)} {late_night}{time.hour}:{time.minute:02d}"

    def turn_display(self, now: WorldTick) -> str:
        return self.turn.format(turn=now.value + 1)

    def observed_time_at(self, now: WorldTick, day_night: DayNightDeclaration | NoDayNight) -> ObservedTime:
        return ObservedTime(display=day_night.time_text_at(now, self))


def _require_names_only(wording: str, name: str) -> None:
    try:
        written = wording.format(**{name: 1})
    except (KeyError, IndexError, ValueError) as error:
        raise ValueOutOfRangeException(f"ClockWording.{name} must name only {{{name}}}, got {wording!r}") from error
    if written == wording:
        raise ValueOutOfRangeException(f"ClockWording.{name} must name {{{name}}}, got {wording!r}")
