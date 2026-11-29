from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.declaration.search_texts import SearchTexts
from ai_rpg_world.game_world.domain.exception.surroundings_texts_exception import UnfillableSceneTextException
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from tests.game_world.support.world_design_for_tests import search_texts


class TestSearchTexts:
    """SearchTexts が、何も見つからなかったことを本人が知ったことの文にし、名前を埋める言い回しを断ることを保証する (#2383)。"""

    def test_nothing_found_is_the_written_text_with_no_one_in_it(self) -> None:
        """何も見つからなかったときの文は、作者が書いた「辺りを探したが、何も見つからなかった。」で、人を指さない。"""
        noticed = search_texts().nothing_found_noticed()

        assert (noticed.template.template, dict(noticed.people)) == ("辺りを探したが、何も見つからなかった。", {})

    @pytest.mark.parametrize("text", ["{actor}は辺りを探した。", "{item}は見つからなかった。"])
    def test_wording_with_a_name_to_fill_is_refused(self, text: str) -> None:
        """名前を埋める言い回しは、何も見つからなかったときに埋める名前が無いので、UnfillableSceneTextException で断る。"""
        with pytest.raises(UnfillableSceneTextException):
            SearchTexts(nothing_found=TextWithUnassignedPeople(text))
