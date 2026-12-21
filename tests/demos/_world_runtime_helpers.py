"""tests/demos/test_world_runtime_*.py 用の共有ヘルパー。

旧コードは PR 1〜6 の各テストファイルで ``_create_session`` /
``_name_to_spot_id`` / ``_teleport`` を独立コピーで持っていた。chore
(#240 後続) でここに集約し、各テストは import するだけで使えるようにする。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.support.old_world_session import open_old_world_session

from ai_rpg_world.application.llm.services.llm_client_stub import StubLlmClient
from ai_rpg_world.application.llm.wiring.resolved_runtime_config import (
    ResolvedLlmRuntimeConfig,
)
from ai_rpg_world.domain.world.value_object.spot_id import SpotId
from ai_rpg_world.domain.world_graph.value_object.entity_id import EntityId

REPO_ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = REPO_ROOT / "data" / "scenarios"
FORBIDDEN_LIBRARY_PATH = SCENARIO_DIR / "forbidden_library_demo.json"


def create_world_runtime_session(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    stub: StubLlmClient | None = None,
    *,
    world_id: str = "forbidden_library_demo",
    character_name: str = "カイト",
    runtime_config: ResolvedLlmRuntimeConfig | None = None,
):
    """世界とターンの配線をつないで開き、``runtime`` と ``llm_wiring`` を持つセッションを返す。

    stub を渡さなければ、環境変数が選んだ LLM クライアントのまま。
    """
    return open_old_world_session(
        SCENARIO_DIR / f"{world_id}.json", character_name=character_name, runtime_config=runtime_config, llm_client=stub
    )


def name_to_spot_id(runtime, name: str) -> int:
    """シナリオ上のスポット名から spot_id (int) を引く。

    Args:
        runtime: ``WorldRuntime`` または ``runtime._spot_graph_repo``
            を持つオブジェクト。
        name: スポット名 (例: ``"閲覧室"``)。
    """
    graph = runtime._spot_graph_repo.find_graph()
    for node in graph.iter_spot_nodes():
        if node.name == name:
            return node.spot_id.value
    raise KeyError(f"spot {name!r} not in scenario")


def teleport(runtime, player_id_value: int, spot_id_value: int) -> None:
    """テスト用に entity をスポットへ強制配置する。

    既に置かれている場合は冪等 (no-op)。
    """
    graph = runtime._spot_graph_repo.find_graph()
    eid = EntityId.create(player_id_value)
    if graph.presence_at(SpotId.create(spot_id_value)).is_present(eid):
        return
    try:
        graph.unplace_entity(eid)
    except Exception:
        # まだ未配置の場合は無視
        pass
    graph.place_entity(eid, SpotId.create(spot_id_value))
    runtime._spot_graph_repo.save(graph)
