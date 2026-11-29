"""遊びの進行の集約のすべてが memento を持ち、JSON の変換が登録されていることを見張る (#2346)。"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from typing import get_type_hints

from ai_rpg_world.eventing import AggregateRoot
from ai_rpg_world.play_session import domain
from ai_rpg_world.play_session.infrastructure.persistence.play_session_codecs import PLAY_SESSION_CODECS


def _aggregates() -> dict[str, type]:
    found: dict[str, type] = {}
    for module_info in pkgutil.walk_packages(domain.__path__, domain.__name__ + "."):
        module = importlib.import_module(module_info.name)
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ == module.__name__ and issubclass(cls, AggregateRoot) and cls is not AggregateRoot:
                found[name] = cls
    return found


def test_known_aggregates_are_found() -> None:
    """集約を探す処理が、配役と巡りを見つける (探し方が壊れて空振りしないため)。"""
    assert {"Cast", "TurnRounds"} <= _aggregates().keys()


def test_every_aggregate_has_memento_and_a_codec() -> None:
    """memento・from_memento・変換のどれかが無い集約があるとき、その名前を挙げて落ちる。集約を足す PR は、同じ PR で変換も登録する。"""
    registered = PLAY_SESSION_CODECS.memento_types()

    missing = sorted(
        name
        for name, aggregate in _aggregates().items()
        if not callable(getattr(aggregate, "from_memento", None))
        or not callable(getattr(aggregate, "memento", None))
        or get_type_hints(aggregate.memento)["return"] not in registered
    )

    assert missing == []
