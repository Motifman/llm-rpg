"""Being 集約。経験を持つ主体で、世界や run を跨いで残る。

記憶は集約に入れず、``BeingId`` をキーにした保存先がそれぞれ持つ。記憶の保存先は書き込みが多く、集約に閉じると
ロックで競合するため。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.being.contract import EnvironmentEntry
from ai_rpg_world.being.domain.being_attachment import BeingAttachment
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.domain.being.exception.being_exceptions import (
    BeingAlreadyAttachedException,
    BeingIntroducedToItselfException,
    BeingNotAttachedException,
    BeingValidationException,
)
from ai_rpg_world.eventing import AggregateRoot, DomainEvent


@final
@dataclass(frozen=True)
class BeingMemento:
    being_id: BeingId
    persona: Persona
    attachment: BeingAttachment | None


class Being(AggregateRoot[DomainEvent]):
    def __init__(
        self,
        being_id: BeingId,
        persona: Persona,
        attachment: BeingAttachment | None = None,
    ) -> None:
        super().__init__()
        if not isinstance(being_id, BeingId):
            raise BeingValidationException(f"being_id must be BeingId, got {type(being_id).__name__}")
        if not isinstance(persona, Persona):
            raise BeingValidationException(f"persona must be Persona, got {type(persona).__name__}")
        if attachment is not None and not isinstance(attachment, BeingAttachment):
            raise BeingValidationException(
                f"attachment must be BeingAttachment or None, got {type(attachment).__name__}"
            )
        self._being_id = being_id
        self._persona = persona
        self._attachment: BeingAttachment | None = attachment

    @classmethod
    def from_memento(cls, memento: BeingMemento) -> Being:
        return cls(memento.being_id, memento.persona, memento.attachment)

    def memento(self) -> BeingMemento:
        return BeingMemento(being_id=self._being_id, persona=self._persona, attachment=self._attachment)

    @property
    def being_id(self) -> BeingId:
        return self._being_id

    @property
    def persona(self) -> Persona:
        return self._persona

    @property
    def attachment(self) -> BeingAttachment | None:
        return self._attachment

    @property
    def is_attached(self) -> bool:
        return self._attachment is not None

    def current_environment_name(self) -> str:
        """入っていなければ ``BeingNotAttachedException`` で断る。"""
        return self._current_attachment().environment_name

    def known_facts_here(self) -> str | None:
        """入っていなければ ``BeingNotAttachedException`` で断る。人柄に混ぜると別の環境へ持ち越すので分けて持つ (D2222)。"""
        return self._current_attachment().known_facts

    def _current_attachment(self) -> BeingAttachment:
        if self._attachment is None:
            raise BeingNotAttachedException(f"Being({self._being_id}) is not attached")
        return self._attachment

    def attach(self, attachment: BeingAttachment) -> None:
        """乗り換えるときは先に ``detach`` する。同時に入れる環境は 1 つまで。"""
        if not isinstance(attachment, BeingAttachment):
            raise BeingValidationException(f"attachment must be BeingAttachment, got {type(attachment).__name__}")
        if self._attachment is not None:
            raise BeingAlreadyAttachedException(
                f"Being({self._being_id}) is already attached to {self._attachment}; detach first to switch"
            )
        self._attachment = attachment

    def enter(self, environment_id: str, entry: EnvironmentEntry) -> None:
        if any(introduction.name == self._persona.name for introduction in entry.introductions):
            raise BeingIntroducedToItselfException(
                f"Being({self._being_id}) is introduced to itself as {self._persona.name!r}"
            )
        self.attach(
            BeingAttachment(
                environment_id=environment_id, environment_name=entry.environment_name, known_facts=entry.known_facts
            )
        )

    def detach(self) -> None:
        """入っていなければ ``BeingNotAttachedException`` で断る。離れても記憶は Being に残る。

        外したことを知らせるドメインイベントは、反応する処理ができたときに足す (design_decisions D1469-4)。
        """
        if self._attachment is None:
            raise BeingNotAttachedException(f"Being({self._being_id}) is not attached")
        self._attachment = None

    def move_to(self, attachment: BeingAttachment) -> None:
        """入っていれば外してから入り、入っていなければそのまま入る。"""
        if not isinstance(attachment, BeingAttachment):
            raise BeingValidationException(f"attachment must be BeingAttachment, got {type(attachment).__name__}")
        self._attachment = None
        self.attach(attachment)

    def __repr__(self) -> str:
        return f"Being(being_id={self._being_id!r}, persona={self._persona!r}, attachment={self._attachment!r})"


__all__ = ["Being", "BeingMemento"]
