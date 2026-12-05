"""MonsterPerceptions が、獣が死んだときの文に書けるもの (倒した人と獣の呼び名) だけを受け取ることを保証する。"""

from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.declaration.verb.monster_perceptions import MonsterPerceptions
from ai_rpg_world.game_world.domain.exception.monster_declaration_exception import (
    MonsterPerceptionNotFittingException,
)
from tests.game_world.support.verb_declarations_for_tests import lever_pulled_quietly, seen_clearly_only


def _died(witness: str) -> MonsterPerceptions:
    return MonsterPerceptions(died=replace(lever_pulled_quietly(), witness=seen_clearly_only(witness)))


def test_died_text_may_name_the_killer_and_the_beast() -> None:
    """死んだ文には、倒した人 {actor} と獣の呼び名 {monster} を書ける。"""
    _died("{actor}の一撃で、{monster}が倒れた。")


def test_died_text_naming_a_target_is_refused() -> None:
    """死んだ文に相手 {target} を書くと、埋める人がいないので MonsterPerceptionNotFittingException で断る。"""
    with pytest.raises(MonsterPerceptionNotFittingException):
        _died("{monster}が{target}の前で倒れた。")


def test_died_perception_with_a_target_text_is_refused() -> None:
    """死んだ文に相手が見る文 (target) を書くと、相手がいないので MonsterPerceptionNotFittingException で断る。"""
    died = replace(lever_pulled_quietly(), witness=seen_clearly_only("{monster}が倒れた。"))
    with pytest.raises(MonsterPerceptionNotFittingException):
        MonsterPerceptions(died=replace(died, target=seen_clearly_only("目の前で獣が倒れた。")))
