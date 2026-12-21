from __future__ import annotations

import inspect
import sys
import types
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Union, get_origin


def _is_declared_form(value: object) -> bool:
    if isinstance(value, type):
        return value.__module__.startswith("ai_rpg_world.")
    return get_origin(value) in (Union, types.UnionType)


@dataclass(frozen=True)
class NamesElsewhere:
    """TYPE_CHECKING の中でだけ import した型と別名も解けるように、読み込み済みのモジュールから集めた名前。"""

    written_once: Mapping[str, object]
    written_twice: frozenset[str]

    @classmethod
    def in_modules(cls, modules: Iterable[types.ModuleType]) -> NamesElsewhere:
        once: dict[str, object] = {}
        twice: set[str] = set()
        for module in modules:
            for name, value in vars(module).items():
                if _is_declared_form(value) and once.setdefault(name, value) != value:
                    twice.add(name)
        return cls({name: value for name, value in once.items() if name not in twice}, frozenset(twice))

    @classmethod
    def in_game_world(cls) -> NamesElsewhere:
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
