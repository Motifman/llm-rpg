"""GIVE_FROM_LOOT_TABLE の効果が、抽選元の無いときに警告だけを出して後続の効果を続けることを保証する。"""

from __future__ import annotations

import logging

from ai_rpg_world.domain.world.enum.world_enum import ObjectTypeEnum
from ai_rpg_world.domain.world_graph.entity.spot_interior import SpotInterior
from ai_rpg_world.domain.world_graph.entity.spot_object import SpotObject
from ai_rpg_world.domain.world_graph.enum.interaction_effect_type import (
    InteractionEffectTypeEnum,
)
from ai_rpg_world.domain.world_graph.service.world_graph_effect_service import (
    WorldGraphEffectService,
)
from ai_rpg_world.domain.world_graph.value_object.interaction_effect import (
    InteractionEffect,
)
from ai_rpg_world.domain.world_graph.value_object.spot_object_id import SpotObjectId


def _make_interior() -> SpotInterior:
    obj = SpotObject(
        object_id=SpotObjectId.create(1),
        name="test_obj",
        description="t",
        object_type=ObjectTypeEnum.RESOURCE,
        state={},
        interactions=(),
    )
    return SpotInterior(
        sub_locations=(),
        objects=(obj,),
        ground_items=(),
        discoverable_items=(),
    )


def _apply(svc: WorldGraphEffectService, params: dict, *, following=()):
    effect = InteractionEffect(
        effect_type=InteractionEffectTypeEnum.GIVE_FROM_LOOT_TABLE,
        parameters=params,
    )
    return svc.apply_effects(
        effects=(effect, *following),
        interior=_make_interior(),
        acting_object=None,
        world_flags=frozenset(),
    )


class TestSilentSkip:
    """抽選元が無いときは原因を警告し、他の効果を止めない。"""

    def test_repository_uninjected_silent_skip(self, caplog) -> None:
        """抽選Repository未注入は警告し、付与なしで後続の効果を続ける。"""
        svc = WorldGraphEffectService()  # repo 無し

        result = _apply(
            svc,
            {"loot_table_id": 1},
            following=(
                InteractionEffect(
                    effect_type=InteractionEffectTypeEnum.SHOW_MESSAGE,
                    parameters={"message": "採取を続ける"},
                ),
            ),
        )

        # 何も grant されない、例外も投げない
        assert result.item_spec_ids_to_grant == ()
        assert result.messages == ("採取を続ける",)
        assert any(
            record.levelno == logging.WARNING
            and "GIVE_FROM_LOOT_TABLE" in record.message
            and all(token in record.message for token in ("not injected",))
            for record in caplog.records
        )
