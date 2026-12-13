from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.spot_is_lit_condition import SpotIsLitCondition
from ai_rpg_world.game_world.domain.declaration.object_and_item import (
    ChoiceName,
    ChoiceStateKind,
    ChoiceValue,
    ItemSpecDeclaration,
    ItemStateKeyDeclaration,
    LastsIndefinitely,
    LitWhen,
)
from ai_rpg_world.game_world.domain.declaration.spot import SpotDeclaration
from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.objects_and_items import Item, ItemInstanceId, PersonInventory
from ai_rpg_world.game_world.domain.value_object import (
    Capacity,
    DescriptionText,
    DisplayName,
    ItemSpecId,
    StateKeyId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.value_object.hands_needed import HandsNeeded
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from tests.game_world.domain.condition._builders import ALICE, WORLD, vitals
from tests.game_world.support.action_attempt_for_tests import ActionAttemptForTests
from tests.game_world.support.world_design_for_tests import spot
from tests.game_world.support.world_in_memory import world_in_memory

_BY_ALICE = ActionAttemptForTests(actor_id=ALICE)
_ROOM = spot("observatory")

_WICK = ItemStateKeyDeclaration(
    item_spec_id=ItemSpecId("lantern"),
    key=StateKeyId("wick"),
    kind=ChoiceStateKind(choices=(ChoiceName("unlit"), ChoiceName("lit"))),
    initial=ChoiceValue(ChoiceName("lit")),
)
_LANTERN = ItemSpecDeclaration(
    item_spec_id=ItemSpecId("lantern"),
    name=DisplayName("手提げランタン"),
    description=DescriptionText("灯った手提げの明かり"),
    state_keys=(_WICK,),
    lights_up=LitWhen(_WICK.key, ChoiceValue(ChoiceName("lit"))),
    hands_needed=HandsNeeded(1),
    lasts=LastsIndefinitely(),
)


def _room_lit_as(lighting: Lighting) -> SpotDeclaration:
    return replace(_ROOM, atmosphere=replace(_ROOM.atmosphere, lighting=lighting))


def _room(lighting: Lighting, *, carries_lantern: bool = False, holds_lantern: bool = False) -> WorldSession:
    room = _room_lit_as(lighting)
    lit_lantern = Item.come_into_world(ItemInstanceId("lantern-1"), _LANTERN, WorldTick(0))
    world = world_in_memory(
        world=WORLD,
        people=(ALICE,),
        spots=(room,),
        item_specs=(_LANTERN,),
        vitals=(vitals(ALICE),),
        inventories=(PersonInventory.start(ALICE, Capacity(5)),),
        items=(lit_lantern,),
    )
    world.aggregates().whereabouts().place(PersonBody(ALICE), room)
    if carries_lantern or holds_lantern:
        inventory = world.aggregates().inventory(ALICE)
        inventory.receive(lit_lantern.item_id, lit_lantern.spec_id, WorldTick(0))
        if holds_lantern:
            inventory.hold(lit_lantern.item_id, HandsNeeded(1))
    return world


def _is_lit(world: WorldSession) -> bool:
    # 条件には明るいと宣言した場所を渡す。宣言の値ではなく、世界の今の雰囲気を読むことも確かめるため
    return SpotIsLitCondition(spot=_ROOM, failure_text=NoText()).holds(world.facts(), _BY_ALICE)


class TestSpotIsLitCondition:
    """SpotIsLitCondition が、照明・手の灯りをまとめた場所の今の明るさで、場面に物が見える段 (明るい・薄暗い) のときだけ真になることを保証する。"""

    @pytest.mark.parametrize(
        ("lighting", "expected"),
        [
            (Lighting.BRIGHT, True),
            (Lighting.DUSKY, True),
            (Lighting.DARK, False),
            (Lighting.PITCH_DARK, False),
        ],
    )
    def test_lit_only_where_the_scene_shows_objects(self, lighting: Lighting, expected: bool) -> None:
        """灯りを持つ人のいない部屋は、明るい・薄暗いなら真、暗い・真っ暗なら偽になる (場面で物が見えるのは明るい・薄暗いだけ)。"""
        assert _is_lit(_room(lighting)) is expected

    @pytest.mark.parametrize("lighting", [Lighting.DARK, Lighting.PITCH_DARK])
    def test_lit_lantern_in_hand_lights_a_dark_room(self, lighting: Lighting) -> None:
        """停電で暗い・真っ暗になった部屋でも、そこにいる人が灯ったランタンを手に持っていれば真になる。"""
        assert _is_lit(_room(lighting, holds_lantern=True)) is True

    def test_lit_lantern_in_the_pack_does_not_light_the_room(self) -> None:
        """灯ったランタンでも荷の中にしまっていれば、暗い部屋は偽のまま。"""
        assert _is_lit(_room(Lighting.DARK, carries_lantern=True)) is False

    def test_reads_no_subject_and_no_declared_time_or_weather(self) -> None:
        """場所の明るさだけを読むので、主語も、時間帯・天候の宣言も要らない。"""
        condition = SpotIsLitCondition(spot=_ROOM, failure_text=NoText())

        assert condition.requirements() == Requirements.nothing()
