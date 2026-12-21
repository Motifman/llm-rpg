"""段階のある作業を誰かが先に進めたとき、遅れた側に「いまできる手順」を返す。

station_drill の Gemma 4 31B run で、同じ部屋の 2 人が同じ tick に同じ段階を
選び、後の人が 4 回「取りかかる段ではない」で拒否された。拒否には「ここはもう
変わらない。別の場所か別の対象を選ぶこと」が添えられたが、実際には同じ物体の
次の手順が通る状態だった。prompt は tick の頭に作られるので、後の人の選択は
その時点では正しい。
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from ai_rpg_world.application.llm.services.executors.spot_graph_tool_executor import (
    SpotGraphToolExecutor,
)
from ai_rpg_world.application.world_graph.precondition_failure_kind import (
    PreconditionFailureKind,
)
from ai_rpg_world.domain.world_graph.exception.spot_graph_exception import (
    InteractionNotAllowedException,
)

_SCENARIOS = Path(__file__).resolve().parents[5] / "data" / "scenarios"


class TestARecoveringKindIsNotOverridden:
    """待てば戻る・条件が変われば戻る区分は、次の手順があっても上書きしない。"""

    def test_time_recovering_wins_over_an_open_next_step(self) -> None:
        """失敗条件が時間で戻ると宣言されていれば、次の手順が渡されても区分は「時間で回復」のまま。"""
        from ai_rpg_world.application.world_graph.precondition_failure_kind import (
            classify_precondition_failure,
        )
        from ai_rpg_world.domain.world_graph.enum.interaction_condition_type import (
            InteractionConditionTypeEnum,
        )
        from ai_rpg_world.infrastructure.scenario.scenario_loader import ScenarioLoader

        loaded = ScenarioLoader().load_from_file(str(_SCENARIOS / "survival_island_v4_coop.json"))
        bindings = loaded.reactive_object_state_bindings
        interactions = [
            interaction
            for interior in loaded.interiors.values()
            for obj in interior.objects
            for interaction in obj.interactions
        ]
        condition = next(
            c
            for interaction in interactions
            for c in interaction.preconditions
            if c.condition_type is InteractionConditionTypeEnum.OBJECT_STATE
            and classify_precondition_failure(c, bindings=bindings) is PreconditionFailureKind.TIME_RECOVERING
        )
        executor = SpotGraphToolExecutor(
            spot_graph_world_services=MagicMock(),
            player_inventory_repository=MagicMock(),
            item_repository=MagicMock(),
            reactive_object_state_bindings=bindings,
        )

        result = executor._precondition_failure_result(
            InteractionNotAllowedException("まだ戻っていない。", failed_condition=condition),
            open_now=(interactions[0],),
        )

        assert result.trace_payload == {"precondition_failure_kind": "time_recovering"}
        assert "いまできるのは" not in result.message
