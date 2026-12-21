"""#1244の旧確定経路一覧が製品コードとずれないことを保証する。"""

from __future__ import annotations

import ast
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PACKAGE_ROOT = _REPO_ROOT / "src/ai_rpg_world"
_APPLICATION_ROOT = _PACKAGE_ROOT / "application"
_LEGACY_UOW_MODULE = "ai_rpg_world.domain.common.unit_of_work"
_LEGACY_UOW_FACTORY_MODULE = "ai_rpg_world.domain.common.unit_of_work_factory"

_LEGACY_UNIT_OF_WORK_PATHS = {
    "application/social/services/notification_command_service.py",
    "application/social/services/notification_event_handler_service.py",
    "application/social/services/post_command_service.py",
    "application/social/services/reply_command_service.py",
    "application/social/services/user_command_service.py",
}

_LEGACY_UNIT_OF_WORK_FACTORY_PATHS = {
    "application/social/services/notification_event_handler_service.py",
    "application/social/services/relationship_event_handler_service.py",
}


def _relative_paths_importing(module: str, symbol: str) -> set[str]:
    paths: set[str] = set()
    for path in _APPLICATION_ROOT.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            imports_module = isinstance(node, ast.Import) and any(alias.name == module for alias in node.names)
            imports_symbol = (
                isinstance(node, ast.ImportFrom)
                and node.module == module
                and any(alias.name == symbol for alias in node.names)
            )
            if imports_module or imports_symbol:
                paths.add(str(path.relative_to(_PACKAGE_ROOT)))
                break
    return paths


def test_legacy_unit_of_work_imports_match_the_disconnected_allowlist() -> None:
    """旧UnitOfWorkの利用を既知の未接続moduleから増やさず、撤去時は一覧更新を要求する。"""
    actual = _relative_paths_importing(_LEGACY_UOW_MODULE, "UnitOfWork")

    assert actual == _LEGACY_UNIT_OF_WORK_PATHS


def test_legacy_unit_of_work_factory_imports_match_the_disconnected_allowlist() -> None:
    """factory経由で旧UnitOfWorkを生成するhandlerも既知一覧から増やさない。"""
    actual = _relative_paths_importing(_LEGACY_UOW_FACTORY_MODULE, "UnitOfWorkFactory")

    assert actual == _LEGACY_UNIT_OF_WORK_FACTORY_PATHS
