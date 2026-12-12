"""見通せる通路の向こうの場所 (隣の場所) にいる人が、隣の明るさに応じて【現在地と周囲】の接続先の行に出ることを保証する (#2040)。

隣は同じ場所にいるより 1 段見えにくい。明るい隣の人は名前で、薄暗い隣の人は人影で見え、暗い・真っ暗な隣の人は見えない。
"""

from __future__ import annotations

import pytest

from ai_rpg_world.being.contract import PersonInText, TextWithPeople
from ai_rpg_world.game_world.domain.lighting import Lighting, SeesClearly, SeesNothing, SeesShapes, SightQuality
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.perception.oneself import NotDoingAnything, Oneself
from ai_rpg_world.game_world.domain.perception.perceiver import DepartedPerceiver, LivingPerceiver
from ai_rpg_world.game_world.domain.perception.surroundings import (
    NeighborSight,
    SpotContents,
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
)
from ai_rpg_world.game_world.domain.whereabouts.location import AtSpot, OpenArea
from tests.game_world.domain.perception._surroundings_builders import conditions, contents, passage, person, spot
from tests.game_world.support.world_design_for_tests import clock_wording, surroundings_texts, world_words

_WELL = SpotId("well")
_ONESELF = Oneself(
    belongings=(),
    hp=HitPoints(current=100, maximum=100),
    hunger=HungerAmount(0),
    hunger_limit=HungerAmount(100),
    fatigue=FatigueAmount(0),
    fatigue_limit=FatigueAmount(100),
    fatigue_felt=None,
    change=BodyChange(hp=0, hunger=0, fatigue=0),
    doing=NotDoingAnything(),
)


class _Names:
    def spot_name(self, spot_id: SpotId) -> DisplayName:
        return DisplayName(f"{spot_id.value} の名前")

    def item_name(self, item: ItemInstanceId) -> DisplayName:
        raise AssertionError("no items in these scenes")


def _well_with(*handles: int) -> SpotContents:
    return SpotContents(
        spot=spot("well"),
        passages=(),
        sections=(),
        objects=(),
        ground_items=(),
        people=tuple(person(handle) for handle in handles),
        bodies=(),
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
        """明るい隣の 2 人は、接続先の行に「{人}と{人}の姿が見える」と、名前の穴で出る。"""
        neighbor = _well_with(2, 1).seen_from_next_spot_with(SeesClearly())

        assert _destination_line(_seen_over("open", neighbor)) == TextWithPeople(
            template='  - "to_well の通路" → "well の名前"（通行可）  {person_1}と{person_2}の姿が見える',
            people={
                "person_1": PersonInText(handle=1, appearance="1 番の見た目", visible_name=None),
                "person_2": PersonInText(handle=2, appearance="2 番の見た目", visible_name=None),
            },
        )

    def test_people_seen_as_shapes_are_counted(self) -> None:
        """薄暗い隣の 2 人は、名前を出さず「薄暗がりに人影が 2 つ見える」と数だけ出る。"""
        neighbor = _well_with(1, 2).seen_from_next_spot_with(SeesShapes())

        line = _destination_line(_seen_over("open", neighbor))

        assert line.template == '  - "to_well の通路" → "well の名前"（通行可）  薄暗がりに人影が 2 つ見える'

    def test_people_in_the_dark_are_not_shown(self) -> None:
        """暗い隣にいる人は見えず、接続先の行は今までどおり通路と行き先だけになる。"""
        neighbor = _well_with(1).seen_from_next_spot_with(SeesNothing())

        line = _destination_line(_seen_over("open", neighbor))

        assert line.template == '  - "to_well の通路" → "well の名前"（通行可）'

    def test_people_beyond_a_closed_passage_are_not_shown(self) -> None:
        """閉じた通路の行には、その先に見える人がいても出さない。"""
        neighbor = _well_with(1).seen_from_next_spot_with(SeesClearly())

        line = _destination_line(_seen_over("closed", neighbor))

        assert line.template == '  - "to_well の通路" → "well の名前"（通行不可 — 閉じている）'
