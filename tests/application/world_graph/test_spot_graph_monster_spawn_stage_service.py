"""monster出現stageが、確定区間が未配線のときに、依存先へ触れる前に実行を断ることを保証する。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from ai_rpg_world.application.world_graph.spot_graph_monster_spawn_stage_service import (
    MonsterSpawnSlot,
    SpotGraphMonsterSpawnStageService,
)
from ai_rpg_world.domain.common.value_object import WorldTick
from ai_rpg_world.domain.monster.enum.monster_enum import MonsterFactionEnum
from ai_rpg_world.domain.monster.value_object.monster_template import MonsterTemplate
from ai_rpg_world.domain.monster.value_object.monster_template_id import (
    MonsterTemplateId,
)
from ai_rpg_world.domain.monster.value_object.respawn_info import RespawnInfo
from ai_rpg_world.domain.monster.value_object.reward_info import RewardInfo
from ai_rpg_world.domain.player.enum.player_enum import Race
from ai_rpg_world.domain.player.value_object.base_stats import BaseStats
from ai_rpg_world.domain.world.value_object.spot_id import SpotId

SPOT_DEEP_FOREST = SpotId.create(1)


def _make_template(template_id: int = 100, name: str = "wild_dog") -> MonsterTemplate:
    return MonsterTemplate(
        template_id=MonsterTemplateId(template_id),
        name=name,
        base_stats=BaseStats(30, 0, 8, 4, 6, 0.05, 0.1),
        reward_info=RewardInfo(exp=10, gold=0),
        respawn_info=RespawnInfo(respawn_interval_ticks=80, is_auto_respawn=False),
        race=Race.WOLF,
        faction=MonsterFactionEnum.ENEMY,
        description="test wolf",
    )


def _unwired_service(
    slots: tuple[MonsterSpawnSlot, ...],
) -> tuple[SpotGraphMonsterSpawnStageService, tuple[MagicMock, ...]]:
    """未配線時のrepository・world provider接触を検査できるstageを返す。"""
    monster_repository = MagicMock()
    loadout_repository = MagicMock()
    graph_repository = MagicMock()
    time_provider = MagicMock()
    flags_provider = MagicMock()
    weather_provider = MagicMock()
    predicate_evaluator = MagicMock()
    service = SpotGraphMonsterSpawnStageService(
        slots=slots,
        monster_repository=monster_repository,
        skill_loadout_repository=loadout_repository,
        spot_graph_repository=graph_repository,
        time_of_day_provider=time_provider,
        flags_provider=flags_provider,
        weather_type_provider=weather_provider,
        predicate_evaluator=predicate_evaluator,
    )
    dependencies = (
        monster_repository,
        loadout_repository,
        graph_repository,
        time_provider,
        flags_provider,
        weather_provider,
        predicate_evaluator,
    )
    for dependency in dependencies:
        dependency.reset_mock()
    return service, dependencies


def test_missing_scope_rejects_before_reading_or_evaluating() -> None:
    """slotがあれば未配線をrepository参照・条件評価より先に拒否する。"""
    slot = MonsterSpawnSlot(
        slot_key="wolf@forest#0",
        template=_make_template(),
        spot_id=SPOT_DEEP_FOREST,
        day_night_phase_names=("night",),
        required_flags=("ready",),
        forbidden_flags=("blocked",),
        weather_type_names=("STORM",),
    )
    service, dependencies = _unwired_service((slot,))

    with pytest.raises(RuntimeError, match="CommandScopeFactoryが未配線"):
        service.run(WorldTick(1))

    assert all(dependency.mock_calls == [] for dependency in dependencies)


def test_empty_slots_are_a_noop_without_a_scope() -> None:
    """slotが空なら確定区間未配線でも依存先へ触れず終了する。"""
    service, dependencies = _unwired_service(())

    service.run(WorldTick(1))

    assert all(dependency.mock_calls == [] for dependency in dependencies)
