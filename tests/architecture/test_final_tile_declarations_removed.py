"""退役したタイル処理だけが使っていた型を再導入しない。"""

from importlib import import_module

import pytest


@pytest.mark.parametrize(
    ("module_name", "type_name"),
    [
        ("domain.monster.exception.monster_exceptions", "MonsterPursuitException"),
        ("domain.world.enum.world_enum", "EnvironmentTypeEnum"),
        ("application.world.exceptions.base_exception", "WorldSystemErrorException"),
    ],
)
def test_retired_tile_type_is_absent(module_name: str, type_name: str) -> None:
    """発生元が退役したタイル専用の例外と環境区分は、定義を持たない。"""
    module = import_module(f"ai_rpg_world.{module_name}")
    assert not hasattr(module, type_name)
