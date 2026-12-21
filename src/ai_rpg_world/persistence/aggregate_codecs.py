from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar, cast, final

from ai_rpg_world.persistence.stored_memento_exception import (
    MementoNotStorableException,
    StoredMementoUnreadableException,
)

_Memento = TypeVar("_Memento")


class AggregateCodec(Protocol[_Memento]):
    kind: str
    version: int
    memento_type: type[_Memento]

    def to_json(self, memento: _Memento) -> object: ...

    def from_json(self, raw: object) -> _Memento: ...


@final
@dataclass(frozen=True)
class StoredMemento:
    kind: str
    version: int
    state: str


@final
class AggregateCodecs:
    def __init__(self, codecs: Iterable[AggregateCodec[Any]], *, readable_errors: tuple[type[Exception], ...]) -> None:
        self._readable_errors = readable_errors
        self._by_kind: dict[str, AggregateCodec[Any]] = {}
        self._by_type: dict[type, AggregateCodec[Any]] = {}
        for codec in codecs:
            if codec.kind in self._by_kind or codec.memento_type in self._by_type:
                raise ValueError(f"{codec.kind} ({codec.memento_type.__name__}) is registered twice")
            self._by_kind[codec.kind] = codec
            self._by_type[codec.memento_type] = codec

    def memento_types(self) -> frozenset[type]:
        return frozenset(self._by_type)

    def kind_of(self, memento_type: type) -> str:
        codec = self._by_type.get(memento_type)
        if codec is None:
            raise MementoNotStorableException(f"no codec is registered for {memento_type.__name__}")
        return codec.kind

    def stored(self, memento: object) -> StoredMemento:
        codec = self._by_type.get(type(memento))
        if codec is None:
            raise MementoNotStorableException(f"no codec is registered for {type(memento).__name__}")
        written = codec.to_json(memento)
        try:
            state = _STATE_WRITER.encode(written)
        except (TypeError, ValueError) as error:
            raise MementoNotStorableException(f"{codec.kind} cannot be written as JSON: {error}") from error
        return StoredMemento(kind=codec.kind, version=codec.version, state=state)

    def memento(self, stored: StoredMemento, memento_type: type[_Memento]) -> _Memento:
        codec = self._by_kind.get(stored.kind)
        if codec is None:
            raise StoredMementoUnreadableException(f"no codec is registered for kind {stored.kind!r}")
        if codec.memento_type is not memento_type:
            raise StoredMementoUnreadableException(f"a {stored.kind} row is not a {memento_type.__name__}")
        if stored.version != codec.version:
            raise StoredMementoUnreadableException(
                f"a {stored.kind} row has version {stored.version}, but this code reads version {codec.version}"
            )
        try:
            return cast(_Memento, codec.from_json(_STATE_READER.decode(stored.state)))
        except (json.JSONDecodeError, StoredMementoUnreadableException, *self._readable_errors) as error:
            raise StoredMementoUnreadableException(
                f"a {stored.kind} row cannot be read: {type(error).__name__}: {error}"
            ) from error


def _object_without_repeated_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise StoredMementoUnreadableException(f"a key is written more than once in {sorted(key for key, _ in pairs)}")
    return fields


# json.loads と json.dumps は、既定でない引数を渡すと呼ぶたびに読み書きの道具を作り直すので、1 つを使い回す (#2659)
_STATE_READER = json.JSONDecoder(object_pairs_hook=_object_without_repeated_keys)
_STATE_WRITER = json.JSONEncoder(ensure_ascii=False, sort_keys=True, allow_nan=False)
