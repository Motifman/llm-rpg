"""ObservationAppender のテスト（正常・境界・例外）"""

from datetime import datetime
from unittest.mock import MagicMock

import pytest

from ai_rpg_world.application.observation.contracts.dtos import (
    ObservationOutput,
)
from ai_rpg_world.application.observation.contracts.interfaces import IObservationContextBuffer
from ai_rpg_world.application.observation.services.observation_appender import (
    ObservationAppender,
)
from ai_rpg_world.domain.player.value_object.player_id import PlayerId


class TestObservationAppenderExceptions:
    """例外伝播のテスト"""

    def test_append_propagates_buffer_exception(self):
        """buffer.append が例外を投げた場合、その例外を伝播する"""
        buffer = MagicMock(spec=IObservationContextBuffer)
        buffer.append.side_effect = RuntimeError("buffer write failed")
        appender = ObservationAppender(buffer=buffer)

        with pytest.raises(RuntimeError, match="buffer write failed"):
            appender.append(
                player_id=PlayerId(1),
                output=ObservationOutput(prose="test", structured={}),
                occurred_at=datetime.now(),
                game_time_label=None,
            )
