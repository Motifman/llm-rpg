"""世界の保存先は、memento が行にあるものと等しいとき、書き出しを省く (D2659-4)。等しいのに書き出す文の違う形があると、
変更が保存されない。Python では 1 と 1.0 と True が等しいので、そうなる欄が memento に無いことを見張る。"""

from __future__ import annotations

import enum
import types
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields
from typing import Union, get_args, get_origin

import pytest
from tests.game_world.support.forms_of_memento_fields import NamesElsewhere

from ai_rpg_world.game_world.domain.exception.game_world_exception import ValueOutOfRangeException
from ai_rpg_world.game_world.infrastructure.persistence.aggregate_codecs import GAME_WORLD_CODECS

_PLAIN = (int, bool, float, str)


@dataclass(frozen=True)
class _FieldsReached:
    kinds: Mapping[tuple[type, str], frozenset[type]]
    left_out_of_equality: frozenset[str]

    def owners_of_whole_numbers(self) -> list[tuple[type, str]]:
        return sorted(
            (place for place, kinds in self.kinds.items() if int in kinds), key=lambda at: (at[0].__name__, at[1])
        )

    def places_where_equal_values_differ(self) -> set[str]:
        numbers = {place: kinds & {int, bool, float} for place, kinds in self.kinds.items()}
        return {
            f"{owner.__name__}.{name}" for (owner, name), kinds in numbers.items() if float in kinds or len(kinds) > 1
        }


def _fields_reached(memento_types: Iterable[type]) -> _FieldsReached:
    names = NamesElsewhere.in_game_world()
    seen: set[type] = set()
    kinds: dict[tuple[type, str], set[type]] = {}
    left_out: set[str] = set()

    def look_at(written: object, place: tuple[type, str]) -> None:
        if get_origin(written) in (tuple, frozenset, Mapping, Union, types.UnionType):
            for inner in get_args(written):
                if inner is not Ellipsis:
                    look_at(inner, place)
        elif isinstance(written, type):
            if written in _PLAIN:
                kinds.setdefault(place, set()).add(written)
            elif written is not type(None) and not issubclass(written, enum.Enum) and written not in seen:
                look_into(written)
        else:
            raise AssertionError(f"{place[0].__name__}.{place[1]} is written as {written!r}, which is not looked into")

    def look_into(owner: type) -> None:
        seen.add(owner)
        if not owner.__dataclass_params__.eq or "__eq__" not in owner.__dict__:  # type: ignore[attr-defined]
            left_out.add(owner.__name__)
        left_out.update(f"{owner.__name__}.{each.name}" for each in fields(owner) if not each.compare)
        for name, form in names.forms_of_fields(owner).items():
            look_at(form, (owner, name))

    for memento_type in memento_types:
        look_into(memento_type)
    return _FieldsReached({place: frozenset(found) for place, found in kinds.items()}, frozenset(left_out))


_REACHED = _fields_reached(GAME_WORLD_CODECS.memento_types())


def test_no_field_can_hold_equal_values_written_differently() -> None:
    """memento から行き着く欄に、小数の欄と、整数か真偽のどちらも入る欄は無い。足すと、その欄の名前を挙げて落ちる。"""
    assert _REACHED.places_where_equal_values_differ() == set()


def test_every_field_takes_part_in_equality() -> None:
    """memento から行き着く型は、すべての欄を == で比べる。compare=False の欄や、== を持たない型を足すと、名前を挙げて落ちる。"""
    assert _REACHED.left_out_of_equality == frozenset()


@pytest.mark.parametrize(("owner", "name"), _REACHED.owners_of_whole_numbers())
@pytest.mark.parametrize("not_whole_number", [True, 1.0])
def test_whole_number_field_refuses_values_equal_to_a_whole_number(
    owner: type, name: str, not_whole_number: object
) -> None:
    """整数の欄を持つ型は、1 と等しい True と 1.0 を渡して作ると ValueOutOfRangeException で断る (True は型の検査を通るため)。"""
    given: dict[str, object] = {each.name: 1 for each in fields(owner)}

    with pytest.raises(ValueOutOfRangeException, match="must be int"):
        owner(**{**given, name: not_whole_number})


@dataclass(frozen=True)
class _Inner:
    rate: float
    note: int = field(compare=False)


@dataclass(frozen=True)
class _MementoWithFieldsToFind:
    inner: tuple[_Inner, ...]
    count_or_flag: int | bool
    count: int


def test_fields_to_watch_are_found() -> None:
    """奥の小数の欄、整数か真偽の欄、compare=False の欄を持つ memento を渡すと、その 3 つを見つける (探し方が空振りしないため)。"""
    reached = _fields_reached([_MementoWithFieldsToFind])

    assert reached.places_where_equal_values_differ() == {"_Inner.rate", "_MementoWithFieldsToFind.count_or_flag"}
    assert reached.left_out_of_equality == {"_Inner.note"}
