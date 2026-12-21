"""試験を集めたあとの GC が、集めた物をたどらず、試験が作る物だけを見ることを保証する。"""

from __future__ import annotations

import gc
import weakref


def test_collected_tests_are_out_of_reach_of_the_gc() -> None:
    """試験が走るとき、集めた試験と読み込んだモジュールは GC の対象から外れている。"""
    assert gc.get_freeze_count() > 0


class _PointsToItself:
    def __init__(self) -> None:
        self.itself = self


def test_gc_still_runs_for_what_the_tests_make() -> None:
    """試験が作った循環は、gc.collect() を呼ばなくても、物を作り続けるうちに GC が片付ける。"""
    abandoned = weakref.ref(_PointsToItself())
    made: list[list[object]] = []
    while abandoned() is not None and len(made) < 100_000:
        made.append([])

    assert abandoned() is None
