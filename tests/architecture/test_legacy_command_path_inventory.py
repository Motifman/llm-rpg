"""#1244の旧確定経路一覧が製品コードとずれないことを保証する。"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PACKAGE_ROOT = _REPO_ROOT / "src/ai_rpg_world"
_APPLICATION_ROOT = _PACKAGE_ROOT / "application"
_SCOPE_FIELD_PATTERN = re.compile(r"self\._[a-z_]*command_scope_factory")
_LEGACY_UOW_MODULE = "ai_rpg_world.domain.common.unit_of_work"
_LEGACY_UOW_FACTORY_MODULE = "ai_rpg_world.domain.common.unit_of_work_factory"

_RESIDUAL_OPTIONAL_SCOPE_PATHS: set[str] = set()

_MANDATORY_SCOPE_PATHS = {
    "application/monster/services/spot_monster_behavior_tick_service.py",
    "application/llm/services/executors/spot_graph_tool_executor.py",
    "application/player/services/player_death_grace_tick_stage.py",
    "application/trade/services/market_order_expiry_stage.py",
    "application/trade/services/market_service.py",
    "application/trade/services/player_trade_service.py",
    "application/trade/services/trade_command_service.py",
    "application/trade/services/trade_offer_expiry_stage.py",
    "application/world_graph/food_spoilage_stage_service.py",
    "application/world_graph/meeting_command_service.py",
    "application/world_graph/player_outcome_rule_stage_service.py",
    "application/world_graph/player_interaction_application_service.py",
    "application/world_graph/reactive_passage_binding_stage_service.py",
    "application/world_graph/reactive_object_state_binding_stage_service.py",
    "application/world_graph/spot_exploration_application_service.py",
    "application/world_graph/spot_graph_item_transfer_service.py",
    "application/world_graph/spot_graph_merchant_trade_service.py",
    "application/world_graph/spot_graph_day_night_stage_service.py",
    "application/world_graph/spot_graph_environment_stage_service.py",
    "application/world_graph/spot_graph_monster_spawn_stage_service.py",
    "application/world_graph/spot_graph_movement_application_service.py",
    "application/world_graph/spot_graph_needs_decay_stage_service.py",
    "application/world_graph/spot_graph_scenario_event_stage_service.py",
    "application/world_graph/spot_interaction_application_service.py",
    "application/world_graph/status_effects_tick_stage_service.py",
    "application/world_graph/synchronized_action_resolver_stage_service.py",
}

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


def _relative_source_paths_containing(pattern: re.Pattern[str] | str) -> set[str]:
    result: set[str] = set()
    for path in _APPLICATION_ROOT.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        matched = pattern.search(source) if hasattr(pattern, "search") else pattern in source
        if matched:
            result.add(str(path.relative_to(_PACKAGE_ROOT)))
    return result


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


def test_every_command_scope_owner_is_classified() -> None:
    """scope factoryを保持するserviceは、必須経路か残存旧経路へ漏れなく分類される。"""
    actual = _relative_source_paths_containing(_SCOPE_FIELD_PATTERN)

    assert actual == _MANDATORY_SCOPE_PATHS | _RESIDUAL_OPTIONAL_SCOPE_PATHS
    assert _MANDATORY_SCOPE_PATHS.isdisjoint(_RESIDUAL_OPTIONAL_SCOPE_PATHS)


def test_no_public_update_path_retains_an_optional_scope_fallback() -> None:
    """#1244完了後は、factory未配線で旧更新へ戻れる公開入口を一件も許可しない。"""
    assert _RESIDUAL_OPTIONAL_SCOPE_PATHS == set()


def test_legacy_unit_of_work_imports_match_the_disconnected_allowlist() -> None:
    """旧UnitOfWorkの利用を既知の未接続moduleから増やさず、撤去時は一覧更新を要求する。"""
    actual = _relative_paths_importing(_LEGACY_UOW_MODULE, "UnitOfWork")

    assert actual == _LEGACY_UNIT_OF_WORK_PATHS


def test_legacy_unit_of_work_factory_imports_match_the_disconnected_allowlist() -> None:
    """factory経由で旧UnitOfWorkを生成するhandlerも既知一覧から増やさない。"""
    actual = _relative_paths_importing(_LEGACY_UOW_FACTORY_MODULE, "UnitOfWorkFactory")

    assert actual == _LEGACY_UNIT_OF_WORK_FACTORY_PATHS
