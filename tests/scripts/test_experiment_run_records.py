"""run の記録に書く時間の表示を保証する。"""

from __future__ import annotations

import pytest
from scripts.experiment_run_records import format_duration


class TestFormatDuration:
    """format_duration が秒を MM:SS か H:MM:SS に整えることを保証する。"""

    @pytest.mark.parametrize(
        ("seconds", "expected"), [(0, "00:00"), (-100, "00:00"), (90, "01:30"), (3599, "59:59"), (3661, "1:01:01")]
    )
    def test_seconds_are_shown_as_minutes_or_hours(self, seconds: int, expected: str) -> None:
        """0 と負の秒は 00:00、1 時間より短ければ MM:SS、1 時間からは H:MM:SS になる。"""
        assert format_duration(seconds) == expected
