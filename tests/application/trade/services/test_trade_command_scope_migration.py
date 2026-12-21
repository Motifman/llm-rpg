"""TradeCommandServiceの各コマンドが、確定区間を1つずつ作ることを保証する。"""

from __future__ import annotations

import ast
import inspect

from ai_rpg_world.application.trade.services.trade_command_service import TradeCommandService


def test_each_trade_command_uses_one_fresh_scope_and_no_legacy_repository_fields() -> None:
    """4コマンドは各1回だけscopeを作り、旧UoW・repositoryフィールドを保持しない。"""
    source = inspect.getsource(TradeCommandService)
    tree = ast.parse(source)
    forbidden = {
        "_unit_of_work",
        "_trade_repository",
        "_player_inventory_repository",
        "_player_status_repository",
        "_player_profile_repository",
        "_item_repository",
    }
    accessed_attributes = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    assert forbidden.isdisjoint(accessed_attributes)

    methods = {node.name: node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for method_name in (
        "_offer_item_impl",
        "_accept_trade_impl",
        "_cancel_trade_impl",
        "_decline_trade_impl",
    ):
        create_calls = [
            node
            for node in ast.walk(methods[method_name])
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "create"
        ]
        assert len(create_calls) == 1
