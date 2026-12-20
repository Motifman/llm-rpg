"""古い世界の tick を、巻き戻し用の複製を作らずに進める。"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from ai_rpg_world.infrastructure.repository.in_memory_data_store import InMemoryDataStore


# tick の所要時間の 9 割は、巻き戻しに備えて世界を丸ごと写す処理で、巻き戻さなければ写しは捨てられる。
# 巻き戻しが起きたら戻せないので、そのときは必ず落とす。段の失敗は tick の中で飲まれることがあるので、終わりに確かめる。
def advance_ticks_without_rollback_copies(runtime: Any, ticks: int) -> None:
    with (
        patch.object(InMemoryDataStore, "take_snapshot", return_value={}),
        patch.object(InMemoryDataStore, "restore_snapshot", side_effect=RuntimeError("巻き戻せない")) as restore,
    ):
        try:
            for _ in range(ticks):
                runtime.advance_tick()
        finally:
            assert not restore.called, "複製を省いた tick の中で巻き戻しが起きた"
