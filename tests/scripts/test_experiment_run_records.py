"""run の記録を書く部品のうち、時間の表示と、秘密の値を伏せる処理を保証する。"""

from __future__ import annotations

import json

import pytest
from scripts.experiment_run_records import format_duration, mask_secret_values


class TestFormatDuration:
    """format_duration が秒を MM:SS か H:MM:SS に整えることを保証する。"""

    @pytest.mark.parametrize(
        ("seconds", "expected"), [(0, "00:00"), (-100, "00:00"), (90, "01:30"), (3599, "59:59"), (3661, "1:01:01")]
    )
    def test_seconds_are_shown_as_minutes_or_hours(self, seconds: int, expected: str) -> None:
        """0 と負の秒は 00:00、1 時間より短ければ MM:SS、1 時間からは H:MM:SS になる。"""
        assert format_duration(seconds) == expected


class TestSecretsAreMasked:
    """run の記録に秘密の値が残らないことを保証する。"""

    def test_secret_values_are_masked_at_any_depth(self) -> None:
        """名前に API_KEY・token・Authorization を含む欄は、辞書やリストの奥にあっても値が *** になる。文の中に書かれたキーは <masked> になり、ほかの値はそのまま残る。"""
        masked = mask_secret_values(
            {
                "runtime_config": {"OPENAI_API_KEY": "sk-secret"},
                "nested": [{"token": "tok-secret"}, {"plain": "visible"}],
                "headers": {"Authorization": "Bearer hidden-value"},
                "note": "api_key=FAKEVALUE0123456789",
            }
        )

        assert masked == {
            "runtime_config": {"OPENAI_API_KEY": "***"},
            "nested": [{"token": "***"}, {"plain": "visible"}],
            "headers": {"Authorization": "***"},
            "note": "api_key=<masked>",
        }
        assert "secret" not in json.dumps(masked, ensure_ascii=False)
