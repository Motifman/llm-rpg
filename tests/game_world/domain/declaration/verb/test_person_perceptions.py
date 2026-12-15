"""PersonPerceptions が倒れた文・死んだ文・その場で死んだ文に書けるものだけを受け取り、その人の体のある場所で、本人を除いて見える刺激を作ることを保証する。"""

from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import PerceptionDeclaration, SeenByNoOne
from ai_rpg_world.game_world.domain.declaration.verb.person_perceptions import PersonPerceptions
from ai_rpg_world.game_world.domain.exception.perception_exception import (
    PersonPerceptionNotFittingException,
    SeenByNoOneNotAllowedException,
)
from ai_rpg_world.game_world.domain.perception import SightStimulus
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.person import DiedAfterFalling, DiedOnTheSpot
from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts.location import NotAtSpot
from tests.game_world.support.verb_declarations_for_tests import lever_pulled_quietly, seen_clearly_only

_SAYO = PersonId("sayo")
_SQUARE = SpotId("square")


def _perception(witness: str) -> PerceptionDeclaration:
    return replace(lever_pulled_quietly(), witness=seen_clearly_only(witness))


_ON_THE_SPOT = "{actor}が倒れ、そのまま息絶えた。"


def _died(witness: str) -> PersonPerceptions:
    return PersonPerceptions(
        fell=_perception("{actor}が倒れた。"), died=_perception(witness), died_on_the_spot=_perception(_ON_THE_SPOT)
    )


def _fell(witness: str) -> PersonPerceptions:
    return PersonPerceptions(
        fell=_perception(witness),
        died=_perception("{actor}が息を引き取った。"),
        died_on_the_spot=_perception(_ON_THE_SPOT),
    )


def _died_on_the_spot(witness: str) -> PersonPerceptions:
    return PersonPerceptions(
        fell=_perception("{actor}が倒れた。"),
        died=_perception("{actor}が息を引き取った。"),
        died_on_the_spot=_perception(witness),
    )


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
            PersonPerceptions(
                fell=_perception("{actor}が倒れた。"), died=died, died_on_the_spot=_perception(_ON_THE_SPOT)
            )

    def test_died_seen_by_no_one_is_refused(self) -> None:
        """死んだ文を誰にも見えない (witness: unseen) にすると、届ける相手がいなくなるので SeenByNoOneNotAllowedException で断る。"""
        with pytest.raises(SeenByNoOneNotAllowedException):
            PersonPerceptions(
                fell=_perception("{actor}が倒れた。"),
                died=replace(lever_pulled_quietly(), witness=SeenByNoOne()),
                died_on_the_spot=_perception(_ON_THE_SPOT),
            )


class TestDiedAt:
    """PersonPerceptions.died_at が、体のある場所の人に見える刺激を作り、本人には渡さないことを保証する。"""

    def test_dead_at_a_spot_is_seen_there_but_not_by_the_dead(self) -> None:
        """広場で死んだサヨの体があれば、広場の見える刺激を 1 つ作り、サヨ本人は受け取る人から外す。"""
        (sight,) = _died("倒れていた{actor}が、息を引き取った。").died_at(
            _SQUARE, _SAYO, WorldTick(3), DiedAfterFalling()
        )

        assert isinstance(sight, SightStimulus)
        assert (sight.where, sight.involved, sight.withheld_from, sight.kind, sight.at) == (
            _SQUARE,
            (_SAYO,),
            frozenset({_SAYO}),
            StimulusKindInDeliveryOrder.PERSON_DIED_AFTER_FALLING,
            WorldTick(3),
        )

    def test_dead_on_the_way_makes_nothing(self) -> None:
        """体が通路の上 (NotAtSpot) にあれば、見ている人がいないので刺激を作らない。"""
        assert _died("{actor}が息を引き取った。").died_at(NotAtSpot(), _SAYO, WorldTick(3), DiedAfterFalling()) == ()


class TestDiedOnTheSpot:
    """その場で死んだ文が、死んだ人 {actor} だけを書け、体のある場所の人に、ほかと重なっても届く刺激になり、本人には渡さないことを保証する。"""

    def test_text_naming_a_target_is_refused(self) -> None:
        """その場で死んだ文に相手 {target} を書くと、埋める人がいないので PersonPerceptionNotFittingException で断る。"""
        with pytest.raises(PersonPerceptionNotFittingException):
            _died_on_the_spot("{target}の前で、{actor}が息絶えた。")

    def test_seen_by_no_one_is_refused(self) -> None:
        """その場で死んだ文を誰にも見えない (witness: unseen) にすると、SeenByNoOneNotAllowedException で断る。"""
        with pytest.raises(SeenByNoOneNotAllowedException):
            PersonPerceptions(
                fell=_perception("{actor}が倒れた。"),
                died=_perception("{actor}が息を引き取った。"),
                died_on_the_spot=replace(lever_pulled_quietly(), witness=SeenByNoOne()),
            )

    def test_killed_at_a_spot_is_seen_there_even_with_others_but_not_by_the_dead(self) -> None:
        """広場でその場で死んだサヨの体があれば、その場で死んだ文から広場の見える刺激を 1 つ作り、ほかと重なっても届く「その場で死んだ」種類にし、サヨ本人は受け取る人から外す。"""
        (sight,) = _died_on_the_spot("{actor}が倒れ、そのまま息絶えた。").died_at(
            _SQUARE, _SAYO, WorldTick(3), DiedOnTheSpot()
        )

        assert isinstance(sight, SightStimulus)
        (written_as_died,) = _died("{actor}が倒れ、そのまま息絶えた。").died_at(
            _SQUARE, _SAYO, WorldTick(3), DiedAfterFalling()
        )
        assert isinstance(written_as_died, SightStimulus)
        assert (sight.witness, sight.where, sight.withheld_from, sight.kind, sight.at) == (
            written_as_died.witness,
            _SQUARE,
            frozenset({_SAYO}),
            StimulusKindInDeliveryOrder.PERSON_DIED_ON_THE_SPOT,
            WorldTick(3),
        )

    def test_killed_on_the_way_makes_nothing(self) -> None:
        """体が通路の上 (NotAtSpot) にあれば、その場で死んでも刺激を作らない。"""
        assert _died_on_the_spot(_ON_THE_SPOT).died_at(NotAtSpot(), _SAYO, WorldTick(3), DiedOnTheSpot()) == ()


class TestFellTextNamesOnlyTheFallen:
    """倒れた文に書ける呼び名が、倒れた人 {actor} だけで、誰にも見えない文にできないことを保証する。"""

    def test_fell_text_naming_a_target_is_refused(self) -> None:
        """倒れた文に相手 {target} を書くと、埋める人がいないので PersonPerceptionNotFittingException で断る。"""
        with pytest.raises(PersonPerceptionNotFittingException):
            _fell("{target}の前で、{actor}が倒れた。")

    def test_fell_seen_by_no_one_is_refused(self) -> None:
        """倒れた文を誰にも見えない (witness: unseen) にすると、届ける相手がいなくなるので SeenByNoOneNotAllowedException で断る。"""
        with pytest.raises(SeenByNoOneNotAllowedException):
            PersonPerceptions(
                fell=replace(lever_pulled_quietly(), witness=SeenByNoOne()),
                died=_perception("{actor}が息を引き取った。"),
                died_on_the_spot=_perception(_ON_THE_SPOT),
            )


class TestFellAt:
    """PersonPerceptions.fell_at が、体のある場所の人に、ほかと重なっても届く見える刺激を作り、本人には渡さないことを保証する。"""

    def test_fallen_at_a_spot_is_seen_there_even_with_others_but_not_by_the_fallen(self) -> None:
        """広場で倒れたサヨの体があれば、広場の見える刺激を 1 つ作り、ほかと重なっても届く「倒れた」種類にし、サヨ本人は受け取る人から外す。"""
        (sight,) = _fell("{actor}が倒れ、動かなくなった。").fell_at(_SQUARE, _SAYO, WorldTick(3))

        assert isinstance(sight, SightStimulus)
        assert (sight.where, sight.involved, sight.withheld_from, sight.kind, sight.at) == (
            _SQUARE,
            (_SAYO,),
            frozenset({_SAYO}),
            StimulusKindInDeliveryOrder.PERSON_FELL,
            WorldTick(3),
        )

    def test_fallen_on_the_way_makes_nothing(self) -> None:
        """体が通路の上 (NotAtSpot) にあれば、見ている人がいないので刺激を作らない。"""
        assert _fell("{actor}が倒れた。").fell_at(NotAtSpot(), _SAYO, WorldTick(3)) == ()
