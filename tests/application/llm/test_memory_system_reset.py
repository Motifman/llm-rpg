"""SlidingWindow 以外の記憶システム削除を固定する回帰テスト。"""

import importlib

import pytest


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
