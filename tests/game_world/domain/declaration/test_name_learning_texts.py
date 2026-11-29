from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.declaration.name_learning_texts import NameLearningTexts
from ai_rpg_world.game_world.domain.exception.surroundings_texts_exception import UnfillableSceneTextException
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople


class TestNameLearningTexts:
    """NameLearningTexts が、名前を知ったことの文に、見た目の人 {person} と名前の人 {name} をちょうど書かせることを保証する (#2384)。"""

    @pytest.mark.parametrize(
        "text", ["{person}の名前が分かった。", "{name}というらしい。", "{person}は{name}だと{actor}が言った。"]
    )
    def test_wording_without_exactly_person_and_name_is_refused(self, text: str) -> None:
        """{person} と {name} のどちらかを書かない言い回し、ほかの名前を書く言い回しは、UnfillableSceneTextException で断る。"""
        with pytest.raises(UnfillableSceneTextException):
            NameLearningTexts(learned=TextWithUnassignedPeople(text))

    def test_wording_with_person_and_name_is_kept(self) -> None:
        """「{person}は、{name}というらしい。」は、そのまま持つ。"""
        texts = NameLearningTexts(learned=TextWithUnassignedPeople("{person}は、{name}というらしい。"))

        assert texts.learned.template == "{person}は、{name}というらしい。"
