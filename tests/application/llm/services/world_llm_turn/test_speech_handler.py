"""``handle_speech`` が、世界の規則で断られた発話を例外ではなく失敗の結果として本人に返すことを保証する。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai_rpg_world.application.llm.services.world_llm_turn.speech_handler import (
    handle_speech,
)
from ai_rpg_world.application.speech.exceptions import PlayerNotFoundException
from ai_rpg_world.domain.player.value_object.player_id import PlayerId


class TestDownedSpeakerIsRefusedAsWorldFailure:
    """手番を選ばれたあと同じ tick のうちに倒された本人の speak を、世界の中の失敗として返す観点。"""

    def test_refusal_other_than_downed_is_reraised(self) -> None:
        """PLAYER.DOWNED 以外の SpeechCommandException は失敗の結果にせず、そのまま投げ直す。"""

        def _raise_not_found(*_args, **_kwargs):
            raise PlayerNotFoundException(1)

        wiring = SimpleNamespace(runtime=SimpleNamespace(do_speech=_raise_not_found))

        with pytest.raises(PlayerNotFoundException):
            handle_speech(wiring, PlayerId(1), {"channel": "shout", "content": "誰か来てくれ"}, None)
