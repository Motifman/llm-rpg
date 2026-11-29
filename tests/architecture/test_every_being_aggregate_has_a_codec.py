"""Being の集約のすべてに、memento と JSON の変換が登録されていることを見張る (#2346)。"""

from __future__ import annotations

from typing import get_type_hints

from tests.architecture.test_every_being_aggregate_has_a_memento import _aggregates

from ai_rpg_world.being.infrastructure.persistence.being_codecs import BEING_CODECS, NOT_YET_REGISTERED


def _memento_type(aggregate: type) -> type:
    memento_type: type = get_type_hints(getattr(aggregate, "memento"))["return"]
    return memento_type


def test_every_aggregate_has_a_codec() -> None:
    """変換を登録していない集約があるとき、その名前を挙げて落ちる。集約を足す PR は、同じ PR で変換も登録する。"""
    registered = BEING_CODECS.memento_types() | NOT_YET_REGISTERED

    missing = sorted(name for name, aggregate in _aggregates().items() if _memento_type(aggregate) not in registered)

    assert missing == []


def test_not_yet_registered_lists_only_unregistered_mementos() -> None:
    """登録待ちの表に、もう登録した memento が残っていない。登録したら表から消す。"""
    assert not (NOT_YET_REGISTERED & BEING_CODECS.memento_types())
