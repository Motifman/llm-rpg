from __future__ import annotations

from dataclasses import dataclass

import pytest

from ai_rpg_world.persistence.aggregate_codecs import AggregateCodecs, StoredMemento
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException


class _BrokenRow(Exception):
    pass


class _OtherError(Exception):
    pass


@dataclass(frozen=True)
class _Memento:
    count: int


class _RefusingCodec:
    kind = "refusing"
    version = 1
    memento_type = _Memento

    def __init__(self, error: Exception) -> None:
        self._error = error

    def to_json(self, memento: _Memento) -> object:
        return {"count": memento.count}

    def from_json(self, raw: object) -> _Memento:
        raise self._error


def _row() -> StoredMemento:
    return StoredMemento(kind="refusing", version=1, state='{"count": 1}')


class TestReadableErrors:
    """AggregateCodecs が、登録した側の集約が投げる例外だけを、壊れた行として読めない例外に包むことを保証する。"""

    def test_registered_error_is_reported_as_an_unreadable_row(self) -> None:
        """readable_errors に入れた例外を codec が投げると、StoredMementoUnreadableException に包んで投げる。"""
        codecs = AggregateCodecs([_RefusingCodec(_BrokenRow("count must be positive"))], readable_errors=(_BrokenRow,))

        with pytest.raises(StoredMementoUnreadableException, match="count must be positive"):
            codecs.memento(_row(), _Memento)

    def test_unregistered_error_is_not_mistaken_for_an_unreadable_row(self) -> None:
        """readable_errors に無い例外は、壊れた行ではなくコードの誤りなので、包まずにそのまま投げる。"""
        codecs = AggregateCodecs([_RefusingCodec(_OtherError("bug"))], readable_errors=(_BrokenRow,))

        with pytest.raises(_OtherError):
            codecs.memento(_row(), _Memento)
