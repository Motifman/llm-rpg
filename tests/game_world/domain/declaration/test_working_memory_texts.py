from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.declaration.working_memory_texts import WorkingMemoryTexts
from ai_rpg_world.game_world.domain.exception.game_world_exception import ValueOutOfRangeException

_PREAMBLE = "観測と、あなた自身の行動が時系列に並びます。"
_CLOSING = "行動を 1 つ選んでください。"


class TestWorkingMemoryTexts:
    """WorkingMemoryTexts が、前置きと締めの一文を、名前を書かない文として受け取ることを保証する。"""

    def test_sentences_are_kept(self) -> None:
        """「。」で終わる前置きと締めの一文は、そのまま持つ。"""
        texts = WorkingMemoryTexts(recent_events_preamble=_PREAMBLE, closing=_CLOSING)

        assert (texts.recent_events_preamble, texts.closing) == (_PREAMBLE, _CLOSING)

    @pytest.mark.parametrize(
        ("preamble", "closing"),
        [
            ("観測と行動が並びます", _CLOSING),
            (_PREAMBLE, "行動を 1 つ選んでください"),
            (_PREAMBLE, "{tool} を 1 つ選んでください。"),
            ("", _CLOSING),
        ],
    )
    def test_text_not_ending_a_sentence_or_naming_something_is_refused(self, preamble: str, closing: str) -> None:
        """「。」で終わらない文・空の文・名前の穴を書いた文は ValueOutOfRangeException を投げる。"""
        with pytest.raises(ValueOutOfRangeException):
            WorkingMemoryTexts(recent_events_preamble=preamble, closing=closing)
