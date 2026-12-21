"""試験を集めたあとの GC が、集めた物をたどらず、試験が作る物だけを見ることを保証する。"""

from __future__ import annotations

import gc


def test_collected_tests_are_out_of_reach_of_the_gc() -> None:
    """試験が走るとき、集めた試験と読み込んだモジュールは GC の対象から外れている。"""
    assert gc.get_freeze_count() > 0


def test_gc_still_runs_for_what_the_tests_make() -> None:
    """集める間だけ止めた GC は、試験が走るときには動いていて、試験が作った循環を片付ける。"""
    assert gc.isenabled()
