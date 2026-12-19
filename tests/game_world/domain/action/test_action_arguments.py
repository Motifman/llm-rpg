from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.action.action_arguments import (
    ArgumentsNotChosen,
    ChosenArguments,
    TextArgumentValue,
)
from ai_rpg_world.game_world.domain.exception.action_argument_exception import BlankTextArgumentException
from ai_rpg_world.game_world.domain.exception.action_exception import ArgumentsNotChosenException
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.value_object import InteractionId
from ai_rpg_world.game_world.domain.value_object.argument_name import ArgumentName
from tests.game_world.support.declarations_for_tests import InteractionForTests

_OPEN_SAFE = InteractionForTests(InteractionId("open_safe"))


class TestTextArgumentValue:
    """TextArgumentValue が、エージェントの渡した空でない文だけを持つことを保証する。"""

    def test_keeps_the_text(self) -> None:
        """「開けゴマ」を渡すと text にそのまま持つ。"""
        assert TextArgumentValue("開けゴマ").text == "開けゴマ"

    @pytest.mark.parametrize("raw", [" 1907 ", "\u30001907\u3000", "\n1907\n", "\t 1907\r\n"])
    def test_strips_surrounding_whitespace(self, raw: str) -> None:
        """前後に半角・全角の空白、改行、タブが付いた「1907」を渡すと、text は前後を削った「1907」になり、付けずに渡した値と等しい。"""
        value = TextArgumentValue(raw)

        assert value.text == "1907"
        assert value == TextArgumentValue("1907")

    def test_keeps_whitespace_inside_the_text(self) -> None:
        """「 サイラム・ドゥエ 　ラス 」を渡すと、前後だけを削り、途中の半角と全角の空白は残して「サイラム・ドゥエ 　ラス」を持つ。"""
        assert TextArgumentValue(" サイラム・ドゥエ \u3000ラス ").text == "サイラム・ドゥエ \u3000ラス"

    @pytest.mark.parametrize("raw", ["", "  \n", "\u3000\u3000"])
    def test_blank_text_raises_domain_exception(self, raw: str) -> None:
        """空の文や、半角・全角の空白と改行だけの文を渡すと BlankTextArgumentException を投げる。"""
        with pytest.raises(BlankTextArgumentException):
            TextArgumentValue(raw)


class TestArgumentsNotChosen:
    """値をまだ選んでいない引数 (ArgumentsNotChosen) が、選んだ引数と同じ頼み方で、選んでいないなりに答えることを保証する。"""

    def test_require_chosen_raises_when_not_chosen(self) -> None:
        """選んでいない引数に require_chosen を頼むと ArgumentsNotChosenException を投げる。"""
        with pytest.raises(ArgumentsNotChosenException):
            ArgumentsNotChosen().require_chosen(_OPEN_SAFE)

    def test_items_of_arguments_not_chosen_are_empty(self) -> None:
        """選んでいない引数が扱う品物は無い。"""
        assert ArgumentsNotChosen().items() == ()


class TestChosenArguments:
    """選んだ引数 (ChosenArguments) が、選んだ値のとおりに答えることを保証する。"""

    def test_require_chosen_passes_when_chosen(self) -> None:
        """選んだ引数に require_chosen を頼んでも何も起きない。"""
        ChosenArguments({ArgumentName("code"): TextArgumentValue("1907")}).require_chosen(_OPEN_SAFE)

    def test_items_of_chosen_arguments_are_the_item_values(self) -> None:
        """選んだ引数が扱う品物は、値のうち品物の印だけ。"""
        pen = ItemInstanceId("pen_1")
        chosen = ChosenArguments({ArgumentName("gift"): pen, ArgumentName("words"): TextArgumentValue("どうぞ")})

        assert chosen.items() == (pen,)
