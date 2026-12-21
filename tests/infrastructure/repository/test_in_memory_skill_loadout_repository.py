"""InMemorySkillLoadoutRepository が、保存した装備を持ち主で引けることを保証する。"""

from __future__ import annotations

from ai_rpg_world.domain.skill.aggregate.skill_loadout_aggregate import SkillLoadoutAggregate
from ai_rpg_world.domain.skill.value_object.skill_loadout_id import SkillLoadoutId
from ai_rpg_world.infrastructure.repository.in_memory_data_store import InMemoryDataStore
from ai_rpg_world.infrastructure.repository.in_memory_skill_loadout_repository import (
    InMemorySkillLoadoutRepository,
)


def test_in_memory_skill_loadout_repository_find_by_owner() -> None:
    """持ち主 100 の装備を保存すると、持ち主 100 で引いたときに同じ装備が返る。"""
    repo = InMemorySkillLoadoutRepository(data_store=InMemoryDataStore())
    loadout = SkillLoadoutAggregate.create(SkillLoadoutId(1), 100, 5, 7)
    repo.save(loadout)

    found = repo.find_by_owner_id(100)
    assert found is not None
    assert found.loadout_id == SkillLoadoutId(1)
