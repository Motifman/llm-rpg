"""PersonPerceptions が死んだ文に書けるものだけを受け取り、死んだ人の体のある場所で、本人を除いて見える刺激を作ることを保証する。"""

from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import SeenByNoOne
from ai_rpg_world.game_world.domain.declaration.verb.person_perceptions import PersonPerceptions
from ai_rpg_world.game_world.domain.exception.perception_exception import (
    PersonPerceptionNotFittingException,
    SeenByNoOneNotAllowedException,
)
from ai_rpg_world.game_world.domain.perception import SightStimulus
from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts.location import NotAtSpot
from tests.game_world.support.verb_declarations_for_tests import lever_pulled_quietly, seen_clearly_only

_SAYO = PersonId("sayo")
_SQUARE = SpotId("square")


def _died(witness: str) -> PersonPerceptions:
    return PersonPerceptions(died=replace(lever_pulled_quietly(), witness=seen_clearly_only(witness)))


class TestDiedTextNamesOnlyTheDead:
    """死んだ文に書ける呼び名が、死んだ人 {actor} だけであることを保証する。"""

    def test_died_text_may_name_the_dead(self) -> None:
        """死んだ文には、死んだ人 {actor} を書ける。"""
        _died("倒れていた{actor}が、息を引き取った。")

    def test_died_text_naming_a_target_is_refused(self) -> None:
        """死んだ文に相手 {target} を書くと、埋める人がいないので PersonPerceptionNotFittingException で断る。"""
        with pytest.raises(PersonPerceptionNotFittingException):
            _died("{target}の前で、{actor}が息を引き取った。")

    def test_died_perception_with_a_target_text_is_refused(self) -> None:
        """死んだ文に相手が見る文 (target) を書くと、相手がいないので PersonPerceptionNotFittingException で断る。"""
        died = replace(
            lever_pulled_quietly(),
            witness=seen_clearly_only("{actor}が息を引き取った。"),
            target=seen_clearly_only("目の前で人が死んだ。"),
        )
        with pytest.raises(PersonPerceptionNotFittingException):
            PersonPerceptions(died=died)

    def test_died_seen_by_no_one_is_refused(self) -> None:
        """死んだ文を誰にも見えない (witness: unseen) にすると、届ける相手がいなくなるので SeenByNoOneNotAllowedException で断る。"""
        with pytest.raises(SeenByNoOneNotAllowedException):
            PersonPerceptions(died=replace(lever_pulled_quietly(), witness=SeenByNoOne()))


class TestDiedAt:
    """PersonPerceptions.died_at が、体のある場所の人に見える刺激を作り、本人には渡さないことを保証する。"""

    def test_dead_at_a_spot_is_seen_there_but_not_by_the_dead(self) -> None:
        """広場で死んだサヨの体があれば、広場の見える刺激を 1 つ作り、サヨ本人は受け取る人から外す。"""
        (sight,) = _died("倒れていた{actor}が、息を引き取った。").died_at(_SQUARE, _SAYO, WorldTick(3))

        assert isinstance(sight, SightStimulus)
        assert (sight.where, sight.involved, sight.withheld_from, sight.at) == (
            _SQUARE,
            (_SAYO,),
            frozenset({_SAYO}),
            WorldTick(3),
        )

    def test_dead_on_the_way_makes_nothing(self) -> None:
        """体が通路の上 (NotAtSpot) にあれば、見ている人がいないので刺激を作らない。"""
        assert _died("{actor}が息を引き取った。").died_at(NotAtSpot(), _SAYO, WorldTick(3)) == ()
