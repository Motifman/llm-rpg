"""物体と道具への操作が、効果を当てる前に、消費する品がそろっているかを確かめることを保証する。"""

from __future__ import annotations

import ast
import inspect
import textwrap

import pytest

from ai_rpg_world.domain.world_graph.service.spot_interaction_service import (
    SpotInteractionService,
)


def _call_lines(function: object, name: str) -> tuple[int, ...]:
    tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    lines: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        called_name = (
            node.func.id
            if isinstance(node.func, ast.Name)
            else node.func.attr
            if isinstance(node.func, ast.Attribute)
            else None
        )
        if called_name == name:
            lines.append(node.lineno)
    return tuple(sorted(lines))


@pytest.mark.parametrize(
    "entrypoint",
    [
        SpotInteractionService.execute_interaction,
        SpotInteractionService.execute_declared_interaction,
    ],
)
def test_spot_interactions_preflight_removals_before_applying_effects(
    entrypoint: object,
) -> None:
    """物体・道具操作は状態変更やloot抽選を始める前に削除量を検証する。"""
    preflight_lines = _call_lines(entrypoint, "_require_effect_item_removals")
    effect_lines = _call_lines(entrypoint, "apply_effects")

    assert preflight_lines
    assert effect_lines
    assert max(preflight_lines) < min(effect_lines)
