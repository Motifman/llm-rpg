from __future__ import annotations

import inspect

import pytest

from ai_rpg_world.being.domain import being_exceptions as moved
from ai_rpg_world.domain.being.exception import being_exceptions as old

_MOVED_CLASSES = sorted(
    name
    for name, value in vars(moved).items()
    if inspect.isclass(value) and issubclass(value, Exception) and value.__module__ == moved.__name__
)


class TestOldModuleShowsTheMovedExceptions:
    """古い Being の例外のモジュールが、being パッケージへ移した例外と同じクラスを見せることを保証する。"""

    @pytest.mark.parametrize("name", _MOVED_CLASSES)
    def test_old_name_is_the_moved_class(self, name: str) -> None:
        """古いモジュールの名前は、移した先と同じクラスを指し、古い側で投げた例外を新しい側の except で受けられる。"""
        assert getattr(old, name) is getattr(moved, name)

    def test_old_module_exports_every_moved_class(self) -> None:
        """古いモジュールの ``__all__`` は、移した先のクラスを 1 つも欠かさずに並べる。"""
        assert sorted(old.__all__) == _MOVED_CLASSES == sorted(moved.__all__)

    def test_moved_exceptions_do_not_derive_from_the_old_domain_base(self) -> None:
        """移した例外の基底は Exception から直に作り、古い domain の共通の例外を継承しない。"""
        assert moved.BeingDomainException.__mro__ == (moved.BeingDomainException, Exception, BaseException, object)
