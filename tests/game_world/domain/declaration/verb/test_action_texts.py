from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.declaration.verb.action_texts import ActionTextKey, ActionTexts
from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    ActionTextMissingException,
    UnfilledNameInActionTextException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from tests.game_world.support.world_design_for_tests import action_texts


def _with(
    *,
    summaries: dict[ActionTextKey, TextWithUnassignedPeople] | None = None,
    without_summary: ActionTextKey | None = None,
    refused: dict[ActionTextKey, TextWithUnassignedPeople] | None = None,
    without_refused: ActionTextKey | None = None,
    ongoing: dict[ActionTextKey, TextWithUnassignedPeople] | None = None,
    without_ongoing: ActionTextKey | None = None,
) -> ActionTexts:
    base = action_texts()
    all_summaries = {**base.summaries, **(summaries or {})}
    all_refused = {**base.refused_summaries, **(refused or {})}
    all_ongoing = {**base.ongoing, **(ongoing or {})}
    if without_summary is not None:
        del all_summaries[without_summary]
    if without_refused is not None:
        del all_refused[without_refused]
    if without_ongoing is not None:
        del all_ongoing[without_ongoing]
    return ActionTexts(summaries=all_summaries, refused_summaries=all_refused, ongoing=all_ongoing)


class TestActionTexts:
    """ActionTexts が、行為の行ごとに要約がそろい、書ける名前だけを書いていることを、作るときに確かめることを保証する。"""

    def test_every_row_needs_a_summary(self) -> None:
        """耳を澄ます行の要約が無いと、作るときに ActionTextMissingException を投げる。"""
        with pytest.raises(ActionTextMissingException):
            _with(without_summary=ActionTextKey.LISTEN)

    def test_name_the_row_cannot_fill_is_refused(self) -> None:
        """移動の行の要約に、移動では埋められない {item} を書くと UnfilledNameInActionTextException を投げる。"""
        with pytest.raises(UnfilledNameInActionTextException):
            _with(summaries={ActionTextKey.TRAVEL: TextWithUnassignedPeople("「{item}」へ移動した")})

    def test_names_the_row_can_fill_are_allowed(self) -> None:
        """渡す行の要約に {target} と {item} を書いても断らない。"""
        texts = _with(summaries={ActionTextKey.HAND_OVER: TextWithUnassignedPeople("「{target}」に「{item}」を渡した")})

        assert texts.summary_of(ActionTextKey.HAND_OVER).template == "「{target}」に「{item}」を渡した"

    def test_every_row_needs_an_ongoing_text(self) -> None:
        """探す行のしていることの文が無いと、作るときに ActionTextMissingException を投げる。"""
        with pytest.raises(ActionTextMissingException, match="search.ongoing"):
            _with(without_ongoing=ActionTextKey.SEARCH)

    def test_name_the_row_cannot_fill_in_an_ongoing_text_is_refused(self) -> None:
        """探す行のしていることの文に、探すでは埋められない {item} を書くと UnfilledNameInActionTextException を投げる。"""
        with pytest.raises(UnfilledNameInActionTextException):
            _with(ongoing={ActionTextKey.SEARCH: TextWithUnassignedPeople("「{item}」を探している")})


class TestRefusedSummary:
    """ActionTexts が、断られたときの要約を全部の行に求め、書ける名前だけを書いていることを確かめることを保証する。"""

    def test_every_row_needs_a_refused_summary(self) -> None:
        """待つ行の断られたときの要約が無いと、作るときに ActionTextMissingException を投げる。"""
        with pytest.raises(ActionTextMissingException, match="wait.refused_summary"):
            _with(without_refused=ActionTextKey.WAIT)

    def test_refused_summary_naming_what_the_row_cannot_fill_is_refused(self) -> None:
        """移動の行の断られたときの要約に {item} を書くと UnfilledNameInActionTextException を投げる。"""
        with pytest.raises(UnfilledNameInActionTextException):
            _with(refused={ActionTextKey.TRAVEL: TextWithUnassignedPeople("「{item}」へ向かおうとした")})

    def test_refused_travel_summary_naming_the_origin_is_refused(self) -> None:
        """断られた移動は出発していないので、移動の行の断られたときの要約に {origin} を書くと UnfilledNameInActionTextException を投げる。"""
        with pytest.raises(UnfilledNameInActionTextException):
            _with(refused={ActionTextKey.TRAVEL: TextWithUnassignedPeople("「{origin}」を出ようとした")})
