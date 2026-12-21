"""見通せる通路の向こうの場所 (隣の場所) にいる人が、隣の明るさに応じて【現在地と周囲】の接続先の行に出ることを保証する (#2040)。

隣は同じ場所にいるより 1 段見えにくい。明るい隣の人は名前で、薄暗い隣の人は人影で見え、暗い・真っ暗な隣の人は見えない。
"""

from __future__ import annotations

import pytest

from ai_rpg_world.being.contract import PersonInText, TextWithPeople
from ai_rpg_world.game_world.domain.lighting import Lighting, SeesClearly, SeesNothing, SeesShapes, SightQuality
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import PersonHandle
from ai_rpg_world.game_world.domain.perception.oneself import NotDoingAnything, Oneself
from ai_rpg_world.game_world.domain.perception.perceiver import DepartedPerceiver, LivingPerceiver
from ai_rpg_world.game_world.domain.perception.surroundings import (
    Down,
    NeighborContents,
    NeighborSight,
    VisibleSurroundings,
)
from ai_rpg_world.game_world.domain.person.life_state import Alive
from ai_rpg_world.game_world.domain.person.shown_body import BodyChange
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    FatigueAmount,
    HitPoints,
    HungerAmount,
    PersonId,
    SpotId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts.location import AtSpot, OpenArea
from tests.game_world.domain.perception._surroundings_builders import conditions, contents, passage, person, spot
from tests.game_world.support.world_design_for_tests import clock_wording, surroundings_texts, world_words
from tests.game_world.support.world_rules_for_tests import world_rules_for_tests

_VIEWER = PersonId("viewer")

_WELL = SpotId("well")
_ONESELF = Oneself(
    belongings=(),
    hp=HitPoints(current=100, maximum=100),
    hunger=HungerAmount(0),
    hunger_rule=world_rules_for_tests().hunger,
    fatigue=FatigueAmount(0),
    fatigue_limit=FatigueAmount(100),
    fatigue_felt=None,
    change=BodyChange(hp=0, hunger=0, fatigue=0),
    status_effects=(),
    doing=NotDoingAnything(),
    ballots=(),
)


class _Names:
    def spot_name(self, spot_id: SpotId) -> DisplayName:
        return DisplayName(f"{spot_id.value} の名前")

    def item_name(self, item: ItemInstanceId) -> DisplayName:
        raise AssertionError("no items in these scenes")


def _well_with(*handles: int, fallen: tuple[int, ...] = ()) -> NeighborContents:
    return NeighborContents(
        spot=_WELL,
        people=tuple(person(handle) for handle in handles),
        bodies=tuple(person(handle, condition=Down()) for handle in fallen),
    )


def _destination_line(surroundings: VisibleSurroundings) -> TextWithPeople:
    here = surroundings.scene_with(surroundings_texts(), _Names(), world_words(), clock_wording(), _ONESELF).here
    assert here is not None
    text = here.text if isinstance(here.text, TextWithPeople) else TextWithPeople(template=here.text, people={})
    [line] = [line for line in text.template.splitlines() if "well の名前" in line]
    return TextWithPeople(template=line, people=text.people)


def _seen_over(state: str, neighbor: NeighborSight) -> VisibleSurroundings:
    return VisibleSurroundings.seen_with(
        SeesClearly(),
        contents(passages=(passage("to_well", to="well", state=state),)),
        conditions(),
        neighbors=(neighbor,),
    )


class TestSightFromNextSpot:
    """Lighting.sight_from_next_spot が、隣の明るさから、通路越しの見え方を 1 段見えにくく決めることを保証する。"""

    @pytest.mark.parametrize(
        ("lighting", "sight"),
        [
            (Lighting.BRIGHT, SeesClearly()),
            (Lighting.DUSKY, SeesShapes()),
            (Lighting.DARK, SeesNothing()),
            (Lighting.PITCH_DARK, SeesNothing()),
        ],
    )
    def test_next_spot_is_seen_one_step_worse(self, lighting: Lighting, sight: SightQuality) -> None:
        """明るい隣は見分けられ、薄暗い隣は人影だけ、暗い隣と真っ暗な隣は何も見えない。"""
        assert lighting.sight_from_next_spot() == sight

    def test_living_person_sees_next_spot_by_its_lighting(self) -> None:
        """生きている人が薄暗い隣を見ると、人影だけが見える (自分の場所の薄暗さなら見分けられるのと違う)。"""
        perceiver = LivingPerceiver(PersonId("alice"), Alive(), AtSpot(_WELL, OpenArea()), attentive=False)

        assert perceiver.sight_into_next_spot(Lighting.DUSKY) == SeesShapes()

    def test_departed_person_sees_next_spot_clearly_in_the_dark(self) -> None:
        """去った人は、自分の場所と同じく、暗い隣も見分けられる。"""
        perceiver = DepartedPerceiver(PersonId("alice"), AtSpot(_WELL, OpenArea()))

        assert perceiver.sight_into_next_spot(Lighting.DARK) == SeesClearly()


class TestSpotsSeenBeyond:
    """SpotContents.spots_seen_beyond が、見通せる状態の、見えている通路の向こうの場所だけを返すことを保証する。"""

    def test_open_passage_leads_the_eye_to_the_far_end(self) -> None:
        """開いている (see_through の) 通路の向こうの井戸は、見える隣になる。"""
        assert contents(passages=(passage("to_well", to="well"),)).spots_seen_beyond() == (_WELL,)

    def test_closed_passage_hides_the_far_end(self) -> None:
        """閉じている (see_through でない) 通路の向こうは、見える隣にならない。"""
        assert contents(passages=(passage("to_well", to="well", state="closed"),)).spots_seen_beyond() == ()

    def test_unrevealed_passage_hides_the_far_end(self) -> None:
        """まだ現れていない通路の向こうは、開いていても見える隣にならない。"""
        assert contents(passages=(passage("to_well", to="well", revealed=False),)).spots_seen_beyond() == ()

    def test_one_way_passage_coming_in_does_not_show_where_it_comes_from(self) -> None:
        """ここへ入ってくるだけの一方通行の通路の向こうは、接続先に出ないので、見える隣にもならない。"""
        coming_in = passage("chute", at="well", to="mine_depths", two_way=False)

        assert contents(passages=(coming_in,)).spots_seen_beyond() == ()

    def test_two_open_passages_to_the_same_spot_show_it_once(self) -> None:
        """同じ井戸へ開いた通路が 2 本あっても、井戸は 1 度だけ数える。"""
        both = (passage("to_well", to="well"), passage("rope", to="well"))

        assert contents(passages=both).spots_seen_beyond() == (_WELL,)


class TestNeighborOnTheDestinationLine:
    """VisibleSurroundings.scene_with が、隣の人を、その場所へ続く見通せる通路の接続先の行の後ろに出すことを保証する。"""

    def test_people_seen_clearly_are_named_on_the_line(self) -> None:
        """明るい隣の 2 人は、接続先の行に「{隣の場所}に、{人}と{人}の姿が見える」と、名前の穴で出る。"""
        neighbor = _well_with(2, 1).seen_with(SeesClearly())

        assert _destination_line(_seen_over("open", neighbor)) == TextWithPeople(
            template='  - "to_well の通路" → "well の名前"（通行可）  well の名前に、{person_1}と{person_2}の姿が見える',
            people={
                "person_1": PersonInText(handle=1, appearance="1 番の見た目", visible_name=None),
                "person_2": PersonInText(handle=2, appearance="2 番の見た目", visible_name=None),
            },
        )

    def test_people_seen_as_shapes_are_counted(self) -> None:
        """薄暗い隣の 2 人は、名前を出さず「{隣の場所}の薄暗がりに、人影が 2 つ見える」と数だけ出る。"""
        neighbor = _well_with(1, 2).seen_with(SeesShapes())

        line = _destination_line(_seen_over("open", neighbor))

        assert (
            line.template
            == '  - "to_well の通路" → "well の名前"（通行可）  well の名前の薄暗がりに、人影が 2 つ見える'
        )

    def test_people_in_the_dark_are_not_shown(self) -> None:
        """暗い隣にいる人は見えず、接続先の行は今までどおり通路と行き先だけになる。"""
        neighbor = _well_with(1).seen_with(SeesNothing())

        line = _destination_line(_seen_over("open", neighbor))

        assert line.template == '  - "to_well の通路" → "well の名前"（通行可）'

    def test_people_beyond_a_closed_passage_are_not_shown(self) -> None:
        """閉じた通路の行には、その先に見える人がいても出さない。"""
        neighbor = _well_with(1).seen_with(SeesClearly())

        line = _destination_line(_seen_over("closed", neighbor))

        assert line.template == '  - "to_well の通路" → "well の名前"（通行不可 — 閉じている）'


class TestNeighborBesideTheRestOfTheScene:
    """隣の人が、同じ場所の人の一覧・別の通路の行・場面の観測と混ざらないことを保証する。"""

    def test_people_here_are_numbered_after_the_people_next_door(self) -> None:
        """隣の 1 人に person_1 を振ると、同じ場所の 1 人は person_2 になり、同じ人の穴として重ならない。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(),
            contents(passages=(passage("to_well", to="well"),), people=(person(3),)),
            conditions(),
            neighbors=(_well_with(1).seen_with(SeesClearly()),),
        )

        here = surroundings.scene_with(surroundings_texts(), _Names(), world_words(), clock_wording(), _ONESELF).here

        assert here is not None and isinstance(here.text, TextWithPeople)
        assert {key: person.handle for key, person in here.text.people.items()} == {"person_1": 1, "person_2": 3}
        assert '  - "{person_2}"' in here.text.template

    def test_each_see_through_passage_to_the_neighbor_shows_the_people(self) -> None:
        """同じ井戸へ開いた通路が 2 本あれば、隣の人は両方の行に出る。閉じた 3 本目の行には出ない。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(),
            contents(
                passages=(
                    passage("to_well", to="well"),
                    passage("rope", to="well"),
                    passage("hatch", to="well", state="closed"),
                )
            ),
            conditions(),
            neighbors=(_well_with(1).seen_with(SeesShapes()),),
        )

        here = surroundings.scene_with(surroundings_texts(), _Names(), world_words(), clock_wording(), _ONESELF).here

        assert here is not None and isinstance(here.text, str)
        assert [line for line in here.text.splitlines() if "well の名前" in line] == [
            '  - "to_well の通路" → "well の名前"（通行可）  well の名前の薄暗がりに、人影が 1 つ見える',
            '  - "rope の通路" → "well の名前"（通行可）  well の名前の薄暗がりに、人影が 1 つ見える',
            '  - "hatch の通路" → "well の名前"（通行不可 — 閉じている）',
        ]

    def test_person_seen_through_two_passages_gets_a_hole_on_each_line(self) -> None:
        """明るい井戸へ開いた通路が 2 本あると、井戸の 1 番は 2 つの行に別の穴で出て、同じ場所の 3 番は person_3 になる。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(),
            contents(passages=(passage("to_well", to="well"), passage("rope", to="well")), people=(person(3),)),
            conditions(),
            neighbors=(_well_with(1).seen_with(SeesClearly()),),
        )

        here = surroundings.scene_with(surroundings_texts(), _Names(), world_words(), clock_wording(), _ONESELF).here

        assert here is not None and isinstance(here.text, TextWithPeople)
        assert {key: person.handle for key, person in here.text.people.items()} == {
            "person_1": 1,
            "person_2": 1,
            "person_3": 3,
        }
        assert (
            '  - "rope の通路" → "well の名前"（通行可）  well の名前に、{person_2}の姿が見える' in here.text.template
        )

    def test_people_next_door_are_not_part_of_the_scene_observation(self) -> None:
        """同じ場所に誰もいなければ、隣に人が見えていても、場面の観測 (perceived_by) は出さない。"""
        surroundings = _seen_over("open", _well_with(1).seen_with(SeesClearly()))

        assert surroundings.perceived_by(_VIEWER, surroundings_texts(), WorldTick(0)) == ()


class TestManyAndFallenPeopleNextDoor:
    """隣に 3 人以上いるときの並べ方と、隣で倒れている人 (死んだ人も含む) の出し方を保証する。"""

    def test_three_people_are_joined_with_commas(self) -> None:
        """明るい隣の 3 人は「と」でなく読点でつなぎ、「{隣の場所}に、{1}、{2}、{3}の姿が見える」と出る。"""
        line = _destination_line(_seen_over("open", _well_with(1, 2, 3).seen_with(SeesClearly())))

        assert (
            line.template
            == '  - "to_well の通路" → "well の名前"（通行可）  well の名前に、{person_1}、{person_2}、{person_3}の姿が見える'
        )

    def test_fallen_person_is_told_apart_from_those_standing(self) -> None:
        """明るい隣で 1 人が立ち 1 人が倒れていると、「{隣の場所}に、{立つ人}の姿と、倒れている{倒れた人}が見える」と出る。"""
        line = _destination_line(_seen_over("open", _well_with(1, fallen=(2,)).seen_with(SeesClearly())))

        assert line.template == (
            '  - "to_well の通路" → "well の名前"（通行可）  well の名前に、{person_1}の姿と、倒れている{person_2}が見える'
        )
        assert line.people["person_2"].handle == 2

    def test_only_fallen_people_are_seen_lying(self) -> None:
        """明るい隣に倒れている 2 人だけがいると、「{隣の場所}に、倒れている{1}と{2}が見える」と出る。"""
        line = _destination_line(_seen_over("open", _well_with(fallen=(1, 2)).seen_with(SeesClearly())))

        assert (
            line.template
            == '  - "to_well の通路" → "well の名前"（通行可）  well の名前に、倒れている{person_1}と{person_2}が見える'
        )

    def test_fallen_shapes_are_counted_apart_in_the_dusk(self) -> None:
        """薄暗い隣で 1 人が立ち 1 人が倒れていると、「{隣の場所}の薄暗がりに、人影が 1 つ、倒れた人影が 1 つ見える」と出る。"""
        line = _destination_line(_seen_over("open", _well_with(1, fallen=(2,)).seen_with(SeesShapes())))

        assert line.template == (
            '  - "to_well の通路" → "well の名前"（通行可）  well の名前の薄暗がりに、人影が 1 つ、倒れた人影が 1 つ見える'
        )

    def test_only_fallen_shapes_in_the_dusk(self) -> None:
        """薄暗い隣に倒れている 1 人だけがいると、「{隣の場所}の薄暗がりに、倒れた人影が 1 つ見える」と出る。"""
        line = _destination_line(_seen_over("open", _well_with(fallen=(1,)).seen_with(SeesShapes())))

        assert (
            line.template
            == '  - "to_well の通路" → "well の名前"（通行可）  well の名前の薄暗がりに、倒れた人影が 1 つ見える'
        )


class TestPlaceNameIsPartOfTheLine:
    """隣に見える人の文に入る場所の名前が、人の穴として読まれないことを保証する。"""

    def test_braces_in_the_place_name_stay_letters(self) -> None:
        """名前が「{well}」の隣に 1 人が見えても、場所の名前は文字のまま出て、人の穴は 1 つだけになる。"""

        class _BracedNames(_Names):
            def spot_name(self, spot_id: SpotId) -> DisplayName:
                return DisplayName(f"{{{spot_id.value}}}")

        surroundings = _seen_over("open", _well_with(1).seen_with(SeesClearly()))

        here = surroundings.scene_with(
            surroundings_texts(), _BracedNames(), world_words(), clock_wording(), _ONESELF
        ).here

        assert here is not None and isinstance(here.text, TextWithPeople)
        assert "  {{well}}に、{person_1}の姿が見える" in here.text.template
        assert list(here.text.people) == ["person_1"]


class TestNextSpotWhereSeen:
    """VisibleSurroundings.next_spot_where_seen が、通路の向こうに見分けて見えている人の居場所だけを答えることを保証する。"""

    def test_person_named_next_door_is_found_there(self) -> None:
        """明るい井戸に見えている 1 番は、井戸にいると答える。"""
        surroundings = _seen_over("open", _well_with(1).seen_with(SeesClearly()))

        assert surroundings.next_spot_where_seen(PersonHandle(1)) == _WELL

    def test_fallen_person_named_next_door_is_found_there(self) -> None:
        """明るい井戸に倒れて見えている 2 番も、井戸にいると答える。"""
        surroundings = _seen_over("open", _well_with(fallen=(2,)).seen_with(SeesClearly()))

        assert surroundings.next_spot_where_seen(PersonHandle(2)) == _WELL

    def test_shape_next_door_is_not_known_by_name(self) -> None:
        """薄暗い井戸の人影は、誰か分からないので、1 番がそこにいるとは答えない。"""
        surroundings = _seen_over("open", _well_with(1).seen_with(SeesShapes()))

        assert surroundings.next_spot_where_seen(PersonHandle(1)) is None
