"""Being の集約がすべて memento を持つことを見張る (#2346)。

保存先 (SQLite) は集約を memento で読み書きする。memento を書き忘れた集約は保存されず、run を開き直すと記憶が途切れる。
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil

from ai_rpg_world.being import domain
from ai_rpg_world.eventing import AggregateRoot


def _aggregates() -> dict[str, type]:
    found: dict[str, type] = {}
    for module_info in pkgutil.walk_packages(domain.__path__, domain.__name__ + "."):
        module = importlib.import_module(module_info.name)
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ == module.__name__ and issubclass(cls, AggregateRoot) and cls is not AggregateRoot:
                found[name] = cls
    return found


def test_known_aggregates_are_found() -> None:
    """集約を探す処理が、Being・短期記憶・エピソード・メモ帳・知り合いの名簿・訪れた場所・記憶のターンを見つける (探し方が壊れて空振りしないため)。"""
    assert {
        "Being",
        "ShortTermMemory",
        "Episode",
        "MemoBook",
        "AcquaintanceRoster",
        "VisitedPlaces",
        "MemoryTurn",
    } <= _aggregates().keys()


def test_every_aggregate_has_memento_and_from_memento() -> None:
    """memento か from_memento を持たない集約があるとき、その名前を挙げて落ちる。集約を足す PR は、同じ PR で memento も足す。"""
    missing = sorted(
        name
        for name, aggregate in _aggregates().items()
        if not (callable(getattr(aggregate, "memento", None)) and callable(getattr(aggregate, "from_memento", None)))
    )

    assert missing == []
