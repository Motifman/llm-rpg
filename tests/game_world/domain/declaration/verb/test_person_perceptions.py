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
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception import BodilyStimulus, SightStimulus
from ai_rpg_world.game_world.domain.perception.people_present import PeopleWhoWereThere
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
from ai_rpg_world.game_world.domain.person import DiedAfterFalling, DiedOnTheSpot
from ai_rpg_world.game_world.domain.person.life_state import HowPersonDied
from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId, Ticks, WorldTick
from ai_rpg_world.game_world.domain.whereabouts.location import AtSpot, NotAtSpot, OpenArea, TravelInProgress
from ai_rpg_world.game_world.domain.whereabouts.route import Route
from tests.game_world.support.verb_declarations_for_tests import lever_pulled_quietly, seen_clearly_only
from tests.game_world.support.world_design_for_tests import nouns, passage, person_perceptions, spot

_SAYO = PersonId("sayo")
_SQUARE = SpotId("square")


def _perception(witness: str) -> PerceptionDeclaration:
    return replace(lever_pulled_quietly(), witness=seen_clearly_only(witness))


_ON_THE_SPOT = "{actor}が倒れ、そのまま息絶えた。"


def _rows(**written: PerceptionDeclaration) -> PersonPerceptions:
    return replace(person_perceptions(), **written)


def _died(witness: str) -> PersonPerceptions:
    return _rows(died=_perception(witness))


def _fell(witness: str) -> PersonPerceptions:
    return _rows(fell=_perception(witness))


def _died_on_the_spot(witness: str) -> PersonPerceptions:
    return _rows(died_on_the_spot=_perception(witness))


_NOUNS = nouns(spots=[spot("square"), spot("bridge"), spot("shrine")])
_HARU_BESIDE = PeopleWhoWereThere({PersonId("haru"): AtSpot(_SQUARE, OpenArea())})
_IN_THE_SQUARE = WhereItHappened(location=AtSpot(_SQUARE, OpenArea()), present=_HARU_BESIDE)
_NOWHERE = WhereItHappened(location=NotAtSpot(), present=_HARU_BESIDE)


def _walking_past_the_bridge() -> WhereItHappened:
    """広場から橋を抜けて祠へ向かい、橋を過ぎた所。"""
    route = Route(SpotId("square"), (passage("lane", ("square", "bridge")), passage("stairs", ("bridge", "shrine"))))
    walking = TravelInProgress(route, passage_index=1, ticks_left_on_passage=Ticks(1), departed_from=SpotId("bridge"))
    return WhereItHappened(location=walking, present=_HARU_BESIDE)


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
            _rows(died=died)

    def test_died_seen_by_no_one_is_refused(self) -> None:
        """死んだ文を誰にも見えない (witness: unseen) にすると、届ける相手がいなくなるので SeenByNoOneNotAllowedException で断る。"""
        with pytest.raises(SeenByNoOneNotAllowedException):
            _rows(died=replace(lever_pulled_quietly(), witness=SeenByNoOne()))


class TestDiedAt:
    """PersonPerceptions.died_at が、体のある場所の人に見える刺激を作り、本人には渡さないことを保証する。"""

    def test_dead_at_a_spot_is_seen_there_but_not_by_the_dead(self) -> None:
        """広場で死んだサヨの体があれば、広場の見える刺激を 1 つ作り、サヨ本人は受け取る人から外す。"""
        (sight,) = _died("倒れていた{actor}が、息を引き取った。").died_at(
            _IN_THE_SQUARE, _SAYO, WorldTick(3), DiedAfterFalling(), _NOUNS
        )

        assert isinstance(sight, SightStimulus)
        assert (sight.where, sight.involved, sight.withheld_from, sight.kind, sight.at) == (
            _SQUARE,
            (_SAYO,),
            frozenset({_SAYO}),
            StimulusKindInDeliveryOrder.PERSON_DIED_AFTER_FALLING,
            WorldTick(3),
        )

    def test_dead_with_no_body_in_the_world_makes_nothing(self) -> None:
        """体がどの場所にも無ければ (運び出されたあと)、見ている人がいないので刺激を作らない。"""
        assert (
            _died("{actor}が息を引き取った。").died_at(_NOWHERE, _SAYO, WorldTick(3), DiedAfterFalling(), _NOUNS) == ()
        )


class TestDiedOnTheSpot:
    """その場で死んだ文が、死んだ人 {actor} だけを書け、体のある場所の人に、ほかと重なっても届く刺激になり、本人には渡さないことを保証する。"""

    def test_text_naming_a_target_is_refused(self) -> None:
        """その場で死んだ文に相手 {target} を書くと、埋める人がいないので PersonPerceptionNotFittingException で断る。"""
        with pytest.raises(PersonPerceptionNotFittingException):
            _died_on_the_spot("{target}の前で、{actor}が息絶えた。")

    def test_seen_by_no_one_is_refused(self) -> None:
        """その場で死んだ文を誰にも見えない (witness: unseen) にすると、SeenByNoOneNotAllowedException で断る。"""
        with pytest.raises(SeenByNoOneNotAllowedException):
            _rows(died_on_the_spot=replace(lever_pulled_quietly(), witness=SeenByNoOne()))

    def test_killed_at_a_spot_is_seen_there_even_with_others_but_not_by_the_dead(self) -> None:
        """広場でその場で死んだサヨの体があれば、その場で死んだ文から広場の見える刺激を 1 つ作り、ほかと重なっても届く「その場で死んだ」種類にし、サヨ本人は受け取る人から外す。"""
        (sight,) = _died_on_the_spot("{actor}が倒れ、そのまま息絶えた。").died_at(
            _IN_THE_SQUARE, _SAYO, WorldTick(3), DiedOnTheSpot(), _NOUNS
        )

        assert isinstance(sight, SightStimulus)
        (written_as_died,) = _died("{actor}が倒れ、そのまま息絶えた。").died_at(
            _IN_THE_SQUARE, _SAYO, WorldTick(3), DiedAfterFalling(), _NOUNS
        )
        assert isinstance(written_as_died, SightStimulus)
        assert (sight.witness, sight.where, sight.withheld_from, sight.kind, sight.at) == (
            written_as_died.witness,
            _SQUARE,
            frozenset({_SAYO}),
            StimulusKindInDeliveryOrder.PERSON_DIED_ON_THE_SPOT,
            WorldTick(3),
        )

    def test_killed_with_no_body_in_the_world_makes_nothing(self) -> None:
        """体がどの場所にも無ければ (運び出されたあと)、その場で死んでも刺激を作らない。"""
        assert _died_on_the_spot(_ON_THE_SPOT).died_at(_NOWHERE, _SAYO, WorldTick(3), DiedOnTheSpot(), _NOUNS) == ()


class TestOwnDeath:
    """死んだ本人に届く文が、死に方で 2 つに分かれ、誰の名前も書けないことを保証する (#2699)。"""

    @pytest.mark.parametrize(
        ("how", "text"),
        [
            (DiedOnTheSpot(), "あなたはその場で息絶えた。"),
            (DiedAfterFalling(), "あなたは倒れて動けないまま、息を引き取った。"),
        ],
    )
    def test_text_follows_how_they_died(self, how: HowPersonDied, text: str) -> None:
        """その場で死んだサヨと、倒れてから死んだサヨに、それぞれの文の、本人の体で知る刺激を作る。"""
        told = person_perceptions().own_death(_SAYO, WorldTick(3), how)

        assert isinstance(told, BodilyStimulus)
        assert (told.person, told.text.template.template, told.at) == (_SAYO, text, WorldTick(3))

    @pytest.mark.parametrize("row", ["own_death_on_the_spot", "own_death_after_falling"])
    def test_naming_anyone_is_refused(self, row: str) -> None:
        """本人への文に {actor} を書くと、誰にやられたかを言う文や埋まらない文になるので、PersonPerceptionNotFittingException で断る。"""
        with pytest.raises(PersonPerceptionNotFittingException):
            replace(person_perceptions(), **{row: TextWithUnassignedPeople("{actor}に殺された。")})


class TestFellTextNamesOnlyTheFallen:
    """倒れた文に書ける呼び名が、倒れた人 {actor} だけで、誰にも見えない文にできないことを保証する。"""

    def test_fell_text_naming_a_target_is_refused(self) -> None:
        """倒れた文に相手 {target} を書くと、埋める人がいないので PersonPerceptionNotFittingException で断る。"""
        with pytest.raises(PersonPerceptionNotFittingException):
            _fell("{target}の前で、{actor}が倒れた。")

    def test_fell_seen_by_no_one_is_refused(self) -> None:
        """倒れた文を誰にも見えない (witness: unseen) にすると、届ける相手がいなくなるので SeenByNoOneNotAllowedException で断る。"""
        with pytest.raises(SeenByNoOneNotAllowedException):
            _rows(fell=replace(lever_pulled_quietly(), witness=SeenByNoOne()))


class TestFellAt:
    """PersonPerceptions.fell_at が、体のある場所の人に、ほかと重なっても届く見える刺激を作り、本人には渡さないことを保証する。"""

    def test_fallen_at_a_spot_is_seen_there_even_with_others_but_not_by_the_fallen(self) -> None:
        """広場で倒れたサヨの体があれば、広場の見える刺激を 1 つ作り、ほかと重なっても届く「倒れた」種類にし、サヨ本人は受け取る人から外す。"""
        (sight,) = _fell("{actor}が倒れ、動かなくなった。").fell_at(_IN_THE_SQUARE, _SAYO, WorldTick(3), _NOUNS)

        assert isinstance(sight, SightStimulus)
        assert (sight.where, sight.involved, sight.withheld_from, sight.kind, sight.at) == (
            _SQUARE,
            (_SAYO,),
            frozenset({_SAYO}),
            StimulusKindInDeliveryOrder.PERSON_FELL,
            WorldTick(3),
        )

    def test_fallen_with_no_body_in_the_world_makes_nothing(self) -> None:
        """体がどの場所にも無ければ (運び出されたあと)、見ている人がいないので刺激を作らない。"""
        assert _fell("{actor}が倒れた。").fell_at(_NOWHERE, _SAYO, WorldTick(3), _NOUNS) == ()


class TestOnTheWay:
    """移動の途中で倒れた人・その場で死んだ人の文が、行き先を言い、歩いていた区間の出発点で見える刺激になることを保証する (#2687)。"""

    @pytest.mark.parametrize("kind", ["fell", "died_on_the_spot"])
    def test_told_with_the_destination_where_they_set_off(self, kind: str) -> None:
        """広場から橋を抜けて祠へ向かうサヨが、橋を過ぎた所で倒れるか死ぬと、橋で見える刺激になり、文は次に通る場所ではなく道のりの終わりの祠を言う。居合わせた人は、起きたときに控えた人のまま。"""
        rows, at, where = person_perceptions(), WorldTick(3), _walking_past_the_bridge()

        (sight,) = (
            rows.fell_at(where, _SAYO, at, _NOUNS)
            if kind == "fell"
            else rows.died_at(where, _SAYO, at, DiedOnTheSpot(), _NOUNS)
        )

        assert isinstance(sight, SightStimulus)
        assert (sight.where, sight.present) == (SpotId("bridge"), _HARU_BESIDE)
        assert sight.described().text.startswith("「shrine」へ向かう途中の{actor}が倒れ、")

    def test_destination_is_refused_in_the_text_of_the_one_who_stood_there(self) -> None:
        """立っていて倒れた文に行き先 {destination} を書くと、埋める場所が無いので PersonPerceptionNotFittingException で断る。"""
        with pytest.raises(PersonPerceptionNotFittingException):
            _fell("「{destination}」へ向かう{actor}が倒れた。")
