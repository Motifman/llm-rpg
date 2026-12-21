"""SlidingWindow 以外の記憶システム削除を固定する回帰テスト。"""

import importlib

import pytest

from ai_rpg_world.application.llm.services.game_tool_registry import DefaultGameToolRegistry
from ai_rpg_world.application.llm.services.tool_catalog import register_default_tools


def test_default_tools_register_no_memory_tools() -> None:
    """ツールカタログは古いメモ・記憶検索・想起ツールを登録せず、環境の道具は登録する。"""
    registry = DefaultGameToolRegistry()

    register_default_tools(registry, speech_enabled=True)
    names = {definition.name for definition, _ in registry.get_definitions_with_resolvers()}

    assert {"memo_add", "memo_list", "memo_done"} & names == set()
    assert "speak" in names
    assert "memory_query" not in names
    assert "memory_recall_subjective" not in names
    assert "memory_working_memory_append" not in names
    assert "memory_subagent" not in names


@pytest.mark.parametrize(
    "module_name",
    [
        "ai_rpg_world.application.llm.services.predictive_memory_retriever",
        "ai_rpg_world.application.llm.services.memory_query_executor",
        "ai_rpg_world.application.llm.services.dsl_evaluator",
        "ai_rpg_world.application.llm.services.passive_subjective_recall_composer",
        "ai_rpg_world.application.llm.services.in_memory_long_term_memory_store",
        "ai_rpg_world.application.llm.services.subagent_runner",
        "ai_rpg_world.infrastructure.llm.sqlite_subjective_episode_store",
        "ai_rpg_world.infrastructure.repository.sqlite_subjective_episode_store",
        "ai_rpg_world.application.llm.services.in_memory_subjective_episode_store",
    ],
)
def test_deleted_memory_modules_are_not_importable(module_name: str) -> None:
    """削除済みの旧記憶実装を import 可能な状態で残さない。"""
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(module_name)
