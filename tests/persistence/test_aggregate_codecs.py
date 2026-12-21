from __future__ import annotations

from dataclasses import dataclass

import pytest

from ai_rpg_world.persistence.aggregate_codecs import AggregateCodecs, StoredMemento
from ai_rpg_world.persistence.stored_memento_exception import (
    MementoNotStorableException,
    StoredMementoUnreadableException,
)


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


@dataclass(frozen=True)
class _MeasuredMemento:
    amount: float


class _MeasuredCodec:
    kind = "measured"
    version = 1
    memento_type = _MeasuredMemento

    def to_json(self, memento: _MeasuredMemento) -> object:
        return {"amount": memento.amount, "量": ["中"]}

    def from_json(self, raw: object) -> _MeasuredMemento:
        assert isinstance(raw, dict)
        return _MeasuredMemento(raw["amount"])


class TestOneRowDoesNotAffectTheNext:
    """AggregateCodecs が、読めない行や書けない値に当たったあとも、次の行をふつうに読み書きすることを保証する。"""

    @pytest.mark.parametrize("broken", ['{"amount": ', '{"amount": 1, "amount": 2}'])
    def test_row_is_read_after_an_unreadable_row(self, broken: str) -> None:
        """途中で切れた行や同じ鍵を 2 度書いた行を断ったあと、正しい行は元の値で読める。"""
        codecs = AggregateCodecs([_MeasuredCodec()], readable_errors=())

        with pytest.raises(StoredMementoUnreadableException):
            codecs.memento(StoredMemento("measured", 1, broken), _MeasuredMemento)

        assert codecs.memento(StoredMemento("measured", 1, '{"amount": 1.5}'), _MeasuredMemento).amount == 1.5

    def test_row_is_written_after_a_number_json_cannot_hold(self) -> None:
        """JSON に無い数 (NaN) は MementoNotStorableException で断り、次の値は鍵の順をそろえ、日本語をそのまま書く。"""
        codecs = AggregateCodecs([_MeasuredCodec()], readable_errors=())

        with pytest.raises(MementoNotStorableException):
            codecs.stored(_MeasuredMemento(float("nan")))

        assert codecs.stored(_MeasuredMemento(1.5)).state == '{"amount": 1.5, "量": ["中"]}'
