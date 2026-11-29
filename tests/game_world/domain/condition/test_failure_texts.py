from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.condition.failure_texts import failure_text_of
from ai_rpg_world.game_world.domain.exception.condition_exception import FailureTextNotPastEventException
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople


class TestFailureTextOf:
    """failure_text_of が、作者の断りの文を、本人が見て分かった過去の出来事の形 (「た。」で終わる) のときだけ受け取ることを保証する。"""

    @pytest.mark.parametrize(
        "text",
        ["金庫の扉はもう開いていた。中は空だった。", "{target}はもう倒れていた。", "閂はもう掛かっていた。\n"],
        ids=["two_sentences", "with_placeholder", "trailing_newline"],
    )
    def test_text_ending_in_ta_is_accepted_as_written(self, text: str) -> None:
        """「た。」で終わる文は、文の数・人のプレースホルダー・末尾の改行にかかわらず、書いたままの文として受け取る。"""
        assert failure_text_of(text) == TextWithUnassignedPeople(text)

    @pytest.mark.parametrize(
        "text",
        ["水門はもう開いている。", "金庫の扉はもう開いていた。中は空だ。", "籠の中の相手には手が届かない", "空だった"],
        ids=["present", "present_last_sentence", "no_period", "past_without_period"],
    )
    def test_text_not_ending_in_ta_is_refused(self, text: str) -> None:
        """最後の文が現在形の文や、句点の無い文は、FailureTextNotPastEventException で断る。"""
        with pytest.raises(FailureTextNotPastEventException):
            failure_text_of(text)
