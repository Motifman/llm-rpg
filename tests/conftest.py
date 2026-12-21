import contextlib
import gc
import sqlite3
from collections.abc import Generator, Iterator
from typing import Any
from unittest.mock import patch

import pytest

_LIVE_API_TIMEOUT_SECONDS = 120


# 集めた試験と読み込んだモジュールは最後まで残る。GC の対象に残すと、試験の間も worker の終了時も、
# 捨てる物が無いのに全部をたどって待たせる。
@pytest.hookimpl(wrapper=True)
def pytest_collection() -> Generator[None, object, object]:
    gc.disable()
    try:
        return (yield)
    finally:
        gc.enable()
        gc.freeze()


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if item.get_closest_marker("live_api") and not item.get_closest_marker("timeout"):
            item.add_marker(pytest.mark.timeout(_LIVE_API_TIMEOUT_SECONDS))


# 記録をファイルに残す run は、時間の半分を確定のたびのディスクへの同期で待つ。
# 同期が守るのは停電で書き込みが消えることだけで、閉じて開き直す試験の結果は変わらない。
@pytest.fixture(scope="session", autouse=True)
def _sqlite_without_waiting_for_the_disk() -> Iterator[None]:
    connect = sqlite3.connect

    def connect_without_sync(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        connection = connect(*args, **kwargs)
        # 壊れたファイルや鍵の掛かったファイルの断りは、試験が見たい所で出させる
        with contextlib.suppress(sqlite3.DatabaseError):
            connection.execute("PRAGMA synchronous=OFF")
        return connection

    with patch.object(sqlite3, "connect", connect_without_sync):
        yield
