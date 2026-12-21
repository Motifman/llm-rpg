"""MonsterAggregate が、追い始めた tick を追っているあいだだけ持つことを保証する。"""

from __future__ import annotations

from ai_rpg_world.domain.common.value_object import WorldTick
from ai_rpg_world.domain.monster.aggregate.monster_aggregate import MonsterAggregate
from ai_rpg_world.domain.monster.enum.monster_enum import (
    MonsterFactionEnum,
    MonsterStatusEnum,
    ReactionPolicyEnum,
)
from ai_rpg_world.domain.monster.value_object.attacker_ref import AttackerRef
from ai_rpg_world.domain.monster.value_object.monster_id import MonsterId
from ai_rpg_world.domain.monster.value_object.monster_template import MonsterTemplate
from ai_rpg_world.domain.monster.value_object.monster_template_id import (
    MonsterTemplateId,
)
from ai_rpg_world.domain.monster.value_object.respawn_info import RespawnInfo
from ai_rpg_world.domain.monster.value_object.reward_info import RewardInfo
from ai_rpg_world.domain.player.enum.player_enum import Race
from ai_rpg_world.domain.player.value_object.base_stats import BaseStats
from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.domain.skill.aggregate.skill_loadout_aggregate import (
    SkillLoadoutAggregate,
)
from ai_rpg_world.domain.skill.value_object.skill_loadout_id import SkillLoadoutId
from ai_rpg_world.domain.world.value_object.spot_id import SpotId


def _template(
    *,
    chase_max_distance: int = 5,
    chase_max_ticks: int = 20,
) -> MonsterTemplate:
    return MonsterTemplate(
        template_id=MonsterTemplateId.create(1),
        name="Wolf",
        base_stats=BaseStats(
            max_hp=20,
            max_mp=0,
            attack=4,
            defense=0,
            speed=1,
            critical_rate=0.0,
            evasion_rate=0.0,
        ),
        reward_info=RewardInfo(exp=1, gold=1),
        respawn_info=RespawnInfo(100, True),
        race=Race.BEAST,
        faction=MonsterFactionEnum.NEUTRAL,
        description="A wolf.",
        reaction_to_attack=ReactionPolicyEnum.ALWAYS_RETALIATE,
        flee_grace_ticks=999,  # この PR では grace に引っかからないよう大きく
        chase_search_ticks=0,  # search phase は分離してテスト済みなので無効化
        chase_max_distance=chase_max_distance,
        chase_max_ticks=chase_max_ticks,
    )


def _monster(template: MonsterTemplate) -> MonsterAggregate:
    return MonsterAggregate(
        monster_id=MonsterId.create(101),
        template=template,
        skill_loadout=SkillLoadoutAggregate.create(
            SkillLoadoutId(1),
            owner_id=101,
            normal_capacity=4,
            awakened_capacity=2,
        ),
        status=MonsterStatusEnum.ALIVE,
        spawned_at_tick=WorldTick(0),
    )


class TestChaseStartedAtTick:
    """`MonsterAggregate.chase_started_at_tick` プロパティの境界。"""

    def test_returns_chase_tick(self) -> None:
        """CHASE 中なら開始 tick を返す。"""
        monster = _monster(_template())
        ref = AttackerRef.of_player(PlayerId(7))
        monster.enter_chase_state(
            attacker_ref=ref,
            last_observed_target_spot_id=SpotId.create(1),
            current_tick=WorldTick(42),
        )
        assert monster.chase_started_at_tick == WorldTick(42)

    def test_chase_none(self) -> None:
        """CHASE でなければ None。"""
        monster = _monster(_template())
        assert monster.chase_started_at_tick is None

    def test_clear_none(self) -> None:
        """clear すると None。"""
        monster = _monster(_template())
        ref = AttackerRef.of_player(PlayerId(7))
        monster.enter_chase_state(
            attacker_ref=ref,
            last_observed_target_spot_id=SpotId.create(1),
            current_tick=WorldTick(42),
        )
        monster.clear_behavior_state_to_idle()
        assert monster.chase_started_at_tick is None
