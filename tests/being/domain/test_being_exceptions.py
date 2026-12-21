from __future__ import annotations

from ai_rpg_world.being.domain.being_exceptions import BeingDomainException


def test_being_domain_exception_does_not_derive_from_the_old_domain_base() -> None:
    """Being の例外の基底は Exception から直に作り、古い domain の共通の例外を継承しない。"""
    assert BeingDomainException.__mro__ == (BeingDomainException, Exception, BaseException, object)
