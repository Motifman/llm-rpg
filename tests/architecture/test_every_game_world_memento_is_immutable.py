"""世界の保存先は、行が変わらないあいだ memento を使い回す (D2659-2)。memento が書き換えられると、書き換えた範囲を
巻き戻したあとの世界にも変更が残るので、登録されたすべての memento が奥まで書き換えられない形であることを見張る。"""

from __future__ import annotations

import enum
import inspect
import sys
import types
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields, is_dataclass, make_dataclass
from typing import Literal, Union, get_args, get_origin

import pytest

from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.people.text_about_people import TextAboutPeople
from ai_rpg_world.game_world.domain.people.text_with_assigned_people import TextWithAssignedPeople
from ai_rpg_world.game_world.domain.person.person_vitals import Busy, NotBusy, PersonVitalsMemento
from ai_rpg_world.game_world.domain.sound.sound_level import SoundLevel
from ai_rpg_world.game_world.domain.sound.sound_network import SoundReach
from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId
from ai_rpg_world.game_world.infrastructure.persistence.aggregate_codecs import GAME_WORLD_CODECS

_PLAIN = frozenset({int, str, bool, float, type(None)})
# 型の上では Mapping だが、作るときに写しを取って書き換えられない形で持つ欄。下の試験が、その持ち方を確かめる
_MAPPINGS_FROZEN_WHEN_MADE = frozenset(
    {(TextWithAssignedPeople, "people"), (TextAboutPeople, "people"), (SoundReach, "levels")}
)


def _is_declared_form(value: object) -> bool:
    if isinstance(value, type):
        return value.__module__.startswith("ai_rpg_world.")
    return get_origin(value) in (Union, types.UnionType)


@dataclass(frozen=True)
class _NamesElsewhere:
    """TYPE_CHECKING の中でだけ import した型と別名も解けるように、読み込み済みのモジュールから集めた名前。"""

    written_once: Mapping[str, object]
    written_twice: frozenset[str]

    @classmethod
    def in_modules(cls, modules: Iterable[types.ModuleType]) -> _NamesElsewhere:
        once: dict[str, object] = {}
        twice: set[str] = set()
        for module in modules:
            for name, value in vars(module).items():
                if _is_declared_form(value) and once.setdefault(name, value) != value:
                    twice.add(name)
        return cls({name: value for name, value in once.items() if name not in twice}, frozenset(twice))

    @classmethod
    def in_game_world(cls) -> _NamesElsewhere:
        return cls.in_modules(
            [module for name, module in sys.modules.items() if name.startswith("ai_rpg_world.game_world.")]
        )

    def forms_of_fields(self, owner: type) -> dict[str, object]:
        """欄の型を、その欄を書いたモジュールの名前で解く。そこに無く、ほかに同じ名前の別の型が 2 つあれば、選ばずに落とす。"""
        forms: dict[str, object] = {}
        for declaring in reversed(owner.__mro__):
            names = {**self.written_once, **vars(sys.modules[declaring.__module__])}
            for field, written in inspect.get_annotations(declaring).items():
                try:
                    forms[field] = eval(written, names) if isinstance(written, str) else written
                except NameError as unknown:
                    if unknown.name in self.written_twice:
                        raise AssertionError(f"{owner.__name__}.{field}: two types are named {unknown.name}") from None
                    raise
        return forms


def _places_that_can_change(memento_types: Iterable[type]) -> set[str]:
    names = _NamesElsewhere.in_game_world()
    seen: set[type] = set()
    found: set[str] = set()

    def look_at(written: object, place: str) -> None:
        origin = get_origin(written)
        if origin is Literal:
            return
        if origin in (tuple, frozenset, Union, types.UnionType):
            for inner in get_args(written):
                if inner is not Ellipsis:
                    look_at(inner, place)
            return
        if not isinstance(written, type) or origin is not None:
            found.add(place)
            return
        if written in seen or written in _PLAIN or issubclass(written, enum.Enum):
            return
        seen.add(written)
        if not is_dataclass(written) or not written.__dataclass_params__.frozen:  # type: ignore[attr-defined]
            found.add(f"{place} ({written.__name__})")
            return
        forms = names.forms_of_fields(written)
        for field in fields(written):
            if (written, field.name) not in _MAPPINGS_FROZEN_WHEN_MADE:
                look_at(forms[field.name], f"{written.__name__}.{field.name}")

    for memento_type in memento_types:
        look_at(memento_type, memento_type.__name__)
    return found


def test_every_memento_cannot_be_changed_however_deep() -> None:
    """登録された memento から欄をたどって行き着く型は、frozen な dataclass・tuple・frozenset・列挙・素の値だけでできている。
    list や dict、書き換えられる dataclass を持つ memento を足すと、その欄の名前を挙げて落ちる。"""
    assert _places_that_can_change(GAME_WORLD_CODECS.memento_types()) == set()


def test_field_type_is_looked_up_in_the_module_that_wrote_it() -> None:
    """Busy という名前の型は 2 つある。PersonVitalsMemento.busy は、同じモジュールに書かれた、していることの文を持つ Busy と読む。"""
    assert _NamesElsewhere.in_game_world().forms_of_fields(PersonVitalsMemento)["busy"] == Busy | NotBusy


def test_name_given_to_two_types_elsewhere_is_not_guessed() -> None:
    """欄を書いたモジュールに無い名前で、ほかのモジュールに同じ名前の別の型が 2 つあると、片方を選ばずに名前を挙げて落ちる。"""
    modules = [types.ModuleType("one"), types.ModuleType("other")]
    for module in modules:
        setattr(module, "Twin", type("Twin", (), {"__module__": f"ai_rpg_world.{module.__name__}"}))
    owner = make_dataclass("Owner", [("twin", "Twin")], frozen=True)

    with pytest.raises(AssertionError, match="Owner.twin: two types are named Twin"):
        _NamesElsewhere.in_modules(modules).forms_of_fields(owner)


@dataclass
class _CanChange:
    count: int


@dataclass(frozen=True)
class _Inner:
    counts: dict[str, int]


@dataclass(frozen=True)
class _MementoWithPlacesThatCanChange:
    fine: tuple[int, ...]
    names: list[str]
    inner: frozenset[_Inner]
    mapping: Mapping[str, int]
    parts: tuple[_CanChange, ...] | None


def test_places_that_can_change_are_found() -> None:
    """list、奥の dict、Mapping、frozen でない dataclass を持つ memento を渡すと、その 4 つの欄を見つける (探し方が空振りしないため)。"""
    owner = "_MementoWithPlacesThatCanChange"

    assert _places_that_can_change([_MementoWithPlacesThatCanChange]) == {
        f"{owner}.names",
        "_Inner.counts",
        f"{owner}.mapping",
        f"{owner}.parts (_CanChange)",
    }


@pytest.mark.parametrize(
    ("owner", "field", "key", "value"),
    [
        (
            lambda given: TextWithAssignedPeople(template="{who}が来た。", people=given),
            "people",
            "who",
            PersonId("alice"),
        ),
        (
            lambda given: TextAboutPeople(template=TextWithUnassignedPeople("{who}が来た。"), people=given),
            "people",
            "who",
            PersonId("alice"),
        ),
        (SoundReach, "levels", SpotId("mine"), SoundLevel(1)),
    ],
)
def test_mapping_allowed_by_name_is_a_copy_that_refuses_writing(owner, field, key, value) -> None:
    """名指しで認めた Mapping の欄は、渡した dict をあとから書き換えても変わらず、書き込もうとすると TypeError になる。"""
    given = {key: value}
    kept = getattr(owner(given), field)

    given.clear()

    assert dict(kept) == {key: value}
    with pytest.raises(TypeError):
        kept[key] = value
