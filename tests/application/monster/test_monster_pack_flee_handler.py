"""MonsterTemplate が、群れについて逃げるのに逃げる長さが 0 の組み合わせを断ることを保証する。"""

from __future__ import annotations

from ai_rpg_world.domain.monster.enum.monster_enum import (
    MonsterFactionEnum,
)
from ai_rpg_world.domain.monster.value_object.monster_template import MonsterTemplate
from ai_rpg_world.domain.monster.value_object.monster_template_id import (
    MonsterTemplateId,
)
from ai_rpg_world.domain.monster.value_object.respawn_info import RespawnInfo
from ai_rpg_world.domain.monster.value_object.reward_info import RewardInfo
from ai_rpg_world.domain.player.enum.player_enum import Race
from ai_rpg_world.domain.player.value_object.base_stats import BaseStats


def _follower_template(
    *,
    pack_flee_follower: bool = True,
    pack_flee_follower_duration: int = 5,
) -> MonsterTemplate:
    return MonsterTemplate(
        template_id=MonsterTemplateId.create(2),
        name="WolfFollower",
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
        description="A follower wolf.",
        pack_flee_follower=pack_flee_follower,
        pack_flee_follower_duration=pack_flee_follower_duration,
    )


class TestNoFollow:
    """群れについて逃げる設定の、矛盾した組み合わせ。"""

    def test_follower_true_duration_zero_template_raises_exception(self) -> None:
        """`pack_flee_follower=True, duration=0` の矛盾組み合わせは
        `MonsterTemplate.__post_init__` のバリデーションで弾かれる
        (handler に到達する前に template 作成が失敗する)。"""
        import pytest as _pytest

        from ai_rpg_world.domain.monster.exception.monster_exceptions import (
            MonsterTemplateValidationException,
        )

        with _pytest.raises(
            MonsterTemplateValidationException,
            match="pack_flee_follower_duration",
        ):
            _follower_template(
                pack_flee_follower=True,
                pack_flee_follower_duration=0,
            )
