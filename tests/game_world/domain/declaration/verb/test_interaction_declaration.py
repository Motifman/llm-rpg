from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.action.argument_declaration import ArgumentDeclaration, ItemArgument, TextArgument
from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    DuplicateArgumentNameException,
    DuplicateArgumentWritesException,
)
from ai_rpg_world.game_world.domain.value_object import DisplayName
from ai_rpg_world.game_world.domain.value_object.argument_name import ArgumentName
from tests.game_world.support.verb_declarations_for_tests import as_declared_interaction, pull_lever


class TestInteractionDeclarationArguments:
    """InteractionDeclaration が、エージェントが渡す引数を名前の重ならない並びとして持つことを保証する。"""

    def test_same_argument_name_twice_raises(self) -> None:
        """arguments に同じ名前 "message" を種類を変えて 2 回書くと、DuplicateArgumentNameException を投げる。"""
        with pytest.raises(DuplicateArgumentNameException):
            pull_lever(
                arguments=(
                    ArgumentDeclaration(
                        name=ArgumentName("message"), kind=TextArgument(writes=DisplayName("書く言葉"))
                    ),
                    ArgumentDeclaration(
                        name=ArgumentName("message"), kind=ItemArgument(writes=DisplayName("品物の名前"))
                    ),
                )
            )

    def test_distinct_argument_names_are_kept_in_the_written_order(self) -> None:
        """arguments に別々の名前を書くと、断らずに書いた順のまま持ち、DeclaredInteraction としても同じ並びが読める。"""
        message = ArgumentDeclaration(name=ArgumentName("message"), kind=TextArgument(writes=DisplayName("書く言葉")))
        offering = ArgumentDeclaration(
            name=ArgumentName("offering"), kind=ItemArgument(writes=DisplayName("品物の名前"))
        )

        declaration = as_declared_interaction(pull_lever(arguments=(message, offering)))

        assert declaration.arguments == (message, offering)

    def test_no_arguments_is_allowed(self) -> None:
        """arguments を空にすると、引数を取らない操作として断らずに作れる。"""
        assert pull_lever(arguments=()).arguments == ()


def _argument(name: str, kind: TextArgument | ItemArgument) -> ArgumentDeclaration:
    return ArgumentDeclaration(name=ArgumentName(name), kind=kind)


class TestInteractionDeclarationArgumentWrites:
    """InteractionDeclaration が、1 つの操作の引数どうしで「何を書くか」の重なりを断ることを保証する (#2482)。"""

    @pytest.mark.parametrize(
        "second_kind",
        [TextArgument(writes=DisplayName("唱える語")), ItemArgument(writes=DisplayName("唱える語"))],
        ids=["text_and_text", "text_and_item"],
    )
    def test_two_arguments_writing_the_same_words_raise_naming_both_and_the_words(
        self, second_kind: TextArgument | ItemArgument
    ) -> None:
        """first に { text: 唱える語 }、second に同じ「唱える語」を文字か品物で書くと、DuplicateArgumentWritesException を投げ、文に操作 pull_lever・引数 first と second・言い方「唱える語」が出る。"""
        with pytest.raises(DuplicateArgumentWritesException) as raised:
            pull_lever(
                arguments=(
                    _argument("first", TextArgument(writes=DisplayName("唱える語"))),
                    _argument("second", second_kind),
                )
            )

        message = str(raised.value)
        assert all(word in message for word in ("pull_lever", "'first'", "'second'", "'唱える語'"))

    def test_only_the_arguments_writing_the_same_words_are_named(self) -> None:
        """3 つの引数のうち first と third だけが「唱える語」で重なると、文には first と third が出て、別の言い方の second は出ない。"""
        with pytest.raises(DuplicateArgumentWritesException) as raised:
            pull_lever(
                arguments=(
                    _argument("first", TextArgument(writes=DisplayName("唱える語"))),
                    _argument("second", TextArgument(writes=DisplayName("書く言葉"))),
                    _argument("third", ItemArgument(writes=DisplayName("唱える語"))),
                )
            )

        message = str(raised.value)
        assert "'first'" in message and "'third'" in message and "'second'" not in message

    def test_arguments_writing_different_words_are_kept(self) -> None:
        """first に「唱える語」、second に「書く言葉」と別の言い方を書くと、断らずに作れる。"""
        first = _argument("first", TextArgument(writes=DisplayName("唱える語")))
        second = _argument("second", TextArgument(writes=DisplayName("書く言葉")))

        assert pull_lever(arguments=(first, second)).arguments == (first, second)

    def test_the_same_words_in_different_interactions_are_kept(self) -> None:
        """2 つの操作がそれぞれ 1 つずつ「唱える語」の引数を持っても、どちらも断らずに作れる。"""
        words = _argument("word", TextArgument(writes=DisplayName("唱える語")))

        assert [pull_lever(arguments=(words,)).arguments for _ in range(2)] == [(words,), (words,)]
