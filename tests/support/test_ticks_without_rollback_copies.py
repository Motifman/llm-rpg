from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.application.world_runtime.world_runtime import create_world_runtime
from ai_rpg_world.infrastructure.unit_of_work.in_memory_unit_of_work import InMemoryUnitOfWork
from tests.support.ticks_without_rollback_copies import advance_ticks_without_rollback_copies

_MINE_VILLAGE = Path(__file__).parents[2] / "data" / "scenarios" / "mine_village_v1.json"


class TestAdvanceTicksWithoutRollbackCopies:
    """巻き戻し用の複製を省いて tick を進めても、巻き戻しが要る失敗を見逃さないことを保証する。"""

    def test_failed_commit_inside_a_tick_fails_the_test(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """tick の中の確定が失敗して巻き戻しになると、tick がその失敗を飲んでも、AssertionError で落ちる。"""
        runtime = create_world_runtime(_MINE_VILLAGE)

        def failing(_unit_of_work: InMemoryUnitOfWork) -> None:
            raise RuntimeError("確定に失敗した")

        monkeypatch.setattr(InMemoryUnitOfWork, "commit_transaction", failing)

        with pytest.raises(AssertionError, match="巻き戻しが起きた"):
            advance_ticks_without_rollback_copies(runtime, 1)
