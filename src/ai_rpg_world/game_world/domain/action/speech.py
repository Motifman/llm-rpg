from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.action.action_arguments import TextArgumentValue
from ai_rpg_world.game_world.domain.action.action_attempt import CopresenceRequirement, WithPerson
from ai_rpg_world.game_world.domain.action.offered_action import (
    CONTENT,
    LISTENER,
    ORDINARY_VOICE,
    REACH,
    SHOUT,
    WHISPER,
    OfferedStep,
)
from ai_rpg_world.game_world.domain.declaration.verb.action_texts import ActionTextKey
from ai_rpg_world.game_world.domain.exception.action_exception import (
    ArgumentsNotChosenException,
    BlankSpeechContentException,
)
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception import NoTarget, NotWhispered, Voice
from ai_rpg_world.game_world.domain.perception.sound_stimulus import CallingByName
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.choice_wording import ChoiceWording

_WHISPER = OfferedStep(REACH, DisplayName(WHISPER))
_ORDINARY_VOICE = OfferedStep(REACH, DisplayName(ORDINARY_VOICE))
_SHOUT = OfferedStep(REACH, DisplayName(SHOUT))


@final
@dataclass(frozen=True)
class Whisper:
    to: PersonId

    def copresence_requirements(self) -> tuple[CopresenceRequirement, ...]:
        return (WithPerson(self.to),)

    def listener(self) -> PersonId | NoTarget:
        return self.to

    def voice_saying(self, content: SpeechContent, learned: TextWithUnassignedPeople) -> Voice:
        return Voice(whispered_to=self.to)

    def offered_steps(self, wording: ChoiceWording) -> tuple[OfferedStep, ...]:
        return (_WHISPER, OfferedStep(LISTENER, wording.person(self.to)))

    def ends_early_as(self, wording: ChoiceWording) -> DisplayName | None:
        return None

    def text_key(self) -> ActionTextKey:
        return ActionTextKey.WHISPER


@final
@dataclass(frozen=True)
class _AloudToward:
    step: OfferedStep
    to: PersonId | NoTarget

    def copresence_requirements(self) -> tuple[CopresenceRequirement, ...]:
        return (WithPerson(self.to),) if isinstance(self.to, PersonId) else ()

    def voice_saying(self, content: SpeechContent, learned: TextWithUnassignedPeople) -> Voice:
        if isinstance(self.to, PersonId):
            return Voice(NotWhispered(), CallingByName(self.to, content.text, learned))
        return Voice(NotWhispered())

    def offered_steps(self, wording: ChoiceWording) -> tuple[OfferedStep, ...]:
        if isinstance(self.to, PersonId):
            return (self.step, OfferedStep(LISTENER, wording.person(self.to)))
        return (self.step,)

    def ends_early_as(self, wording: ChoiceWording) -> DisplayName | None:
        return None if isinstance(self.to, PersonId) else wording.not_toward_anyone()


@final
@dataclass(frozen=True)
class OrdinaryVoice:
    to: PersonId | NoTarget = field(default_factory=NoTarget)

    def copresence_requirements(self) -> tuple[CopresenceRequirement, ...]:
        return self._aloud().copresence_requirements()

    def listener(self) -> PersonId | NoTarget:
        return self.to

    def voice_saying(self, content: SpeechContent, learned: TextWithUnassignedPeople) -> Voice:
        return self._aloud().voice_saying(content, learned)

    def offered_steps(self, wording: ChoiceWording) -> tuple[OfferedStep, ...]:
        return self._aloud().offered_steps(wording)

    def ends_early_as(self, wording: ChoiceWording) -> DisplayName | None:
        return self._aloud().ends_early_as(wording)

    def text_key(self) -> ActionTextKey:
        return ActionTextKey.SPEAK_TO if isinstance(self.to, PersonId) else ActionTextKey.SPEAK

    def _aloud(self) -> _AloudToward:
        return _AloudToward(_ORDINARY_VOICE, self.to)


@final
@dataclass(frozen=True)
class Shout:
    to: PersonId | NoTarget = field(default_factory=NoTarget)

    def copresence_requirements(self) -> tuple[CopresenceRequirement, ...]:
        return self._aloud().copresence_requirements()

    def listener(self) -> PersonId | NoTarget:
        return self.to

    def voice_saying(self, content: SpeechContent, learned: TextWithUnassignedPeople) -> Voice:
        return self._aloud().voice_saying(content, learned)

    def offered_steps(self, wording: ChoiceWording) -> tuple[OfferedStep, ...]:
        return self._aloud().offered_steps(wording)

    def ends_early_as(self, wording: ChoiceWording) -> DisplayName | None:
        return self._aloud().ends_early_as(wording)

    def text_key(self) -> ActionTextKey:
        return ActionTextKey.SHOUT_TO if isinstance(self.to, PersonId) else ActionTextKey.SHOUT

    def _aloud(self) -> _AloudToward:
        return _AloudToward(_SHOUT, self.to)


SpeechReach = Whisper | OrdinaryVoice | Shout


@final
@dataclass(frozen=True)
class SpeechContentNotChosen:
    def written_as(self, values: Mapping[str, TextArgumentValue | ItemInstanceId]) -> SpeechContent:
        written = values.get(CONTENT.name)
        if not isinstance(written, TextArgumentValue):
            raise ArgumentsNotChosenException("the content of the speech was not written")
        return SpeechContent(written.text)

    def chosen_by(self, speaker: PersonId) -> SpeechContent:
        raise ArgumentsNotChosenException(f"{speaker.value} has not chosen what to say")


@final
@dataclass(frozen=True)
class SpeechContent:
    text: str

    def __post_init__(self) -> None:
        if not isinstance(self.text, str) or not self.text.strip():
            raise BlankSpeechContentException(f"SpeechContent must be non-blank, got {self.text!r}")

    def written_as(self, values: Mapping[str, TextArgumentValue | ItemInstanceId]) -> SpeechContent:
        return self

    def chosen_by(self, speaker: PersonId) -> SpeechContent:
        return self
