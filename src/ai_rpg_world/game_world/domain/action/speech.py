from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.action.action_arguments import TextArgumentValue
from ai_rpg_world.game_world.domain.action.action_attempt import CopresenceRequirement, WithPerson
from ai_rpg_world.game_world.domain.action.action_outcome_for_actor import NothingNoticed
from ai_rpg_world.game_world.domain.action.offered_action import (
    CONTENT,
    LISTENER,
    ORDINARY_VOICE,
    REACH,
    SHOUT,
    WHISPER,
    OfferedStep,
)
from ai_rpg_world.game_world.domain.action.unfound_listener import UnfoundListener
from ai_rpg_world.game_world.domain.exception.action_exception import (
    ArgumentsNotChosenException,
    BlankSpeechContentException,
    ListenerCannotBeLeftOutException,
)
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception import NoTarget, NotWhispered, Voice
from ai_rpg_world.game_world.domain.perception.sound_stimulus import NameInWords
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

    def voice_saying(self, speaker: PersonId, content: SpeechContent, learned: TextWithUnassignedPeople) -> Voice:
        return Voice(self.to, (NameInWords(speaker, content.text, learned),))

    def offered_steps(self, wording: ChoiceWording) -> tuple[OfferedStep, ...]:
        return (_WHISPER, OfferedStep(LISTENER, wording.person(self.to)))

    def ends_early_as(self, wording: ChoiceWording) -> DisplayName | None:
        return None

    def calls_someone(self) -> bool:
        return True

    def toward_unfound(self, listener: UnfoundListener) -> Whisper:
        raise ListenerCannotBeLeftOutException(f"a whisper needs {self.to.value} to listen")

    def noticed_by_speaker(self) -> TextAboutPeople | NothingNoticed:
        return NothingNoticed()


@final
@dataclass(frozen=True)
class _AloudToward:
    step: OfferedStep
    to: PersonId | NoTarget | UnfoundListener
    spoken_to_those_present: str

    def copresence_requirements(self) -> tuple[CopresenceRequirement, ...]:
        return (WithPerson(self.to),) if isinstance(self.to, PersonId) else ()

    def listener(self) -> PersonId | NoTarget:
        return self.to if isinstance(self.to, PersonId) else NoTarget()

    def voice_saying(self, speaker: PersonId, content: SpeechContent, learned: TextWithUnassignedPeople) -> Voice:
        # 話の中で自分の名前を言うのは名乗りと同じ (D2437)。相手を決めて名前を呼べば、相手の名前も伝わる (D2384)
        own_name = NameInWords(speaker, content.text, learned)
        if isinstance(self.to, PersonId):
            return Voice(NotWhispered(), (own_name, NameInWords(self.to, content.text, learned)))
        return Voice(NotWhispered(), (own_name,))

    def offered_steps(self, wording: ChoiceWording) -> tuple[OfferedStep, ...]:
        if isinstance(self.to, PersonId):
            return (self.step, OfferedStep(LISTENER, wording.person(self.to)))
        return (self.step,)

    def ends_early_as(self, wording: ChoiceWording) -> DisplayName | None:
        return None if isinstance(self.to, PersonId) else wording.not_toward_anyone()

    def noticed_by_speaker(self) -> TextAboutPeople | NothingNoticed:
        if isinstance(self.to, PersonId | NoTarget):
            return NothingNoticed()
        return self.to.reason().followed_by(_literal(self.spoken_to_those_present))


@final
@dataclass(frozen=True)
class OrdinaryVoice:
    to: PersonId | NoTarget | UnfoundListener = field(default_factory=NoTarget)

    def copresence_requirements(self) -> tuple[CopresenceRequirement, ...]:
        return self._aloud().copresence_requirements()

    def listener(self) -> PersonId | NoTarget:
        return self._aloud().listener()

    def voice_saying(self, speaker: PersonId, content: SpeechContent, learned: TextWithUnassignedPeople) -> Voice:
        return self._aloud().voice_saying(speaker, content, learned)

    def offered_steps(self, wording: ChoiceWording) -> tuple[OfferedStep, ...]:
        return self._aloud().offered_steps(wording)

    def ends_early_as(self, wording: ChoiceWording) -> DisplayName | None:
        return self._aloud().ends_early_as(wording)

    def calls_someone(self) -> bool:
        return isinstance(self.to, PersonId)

    def toward_unfound(self, listener: UnfoundListener) -> OrdinaryVoice:
        # 声に出す話は、その場の誰にでも聞こえるので、向けた相手が選べなくても話せる (D2406)
        return OrdinaryVoice(listener)

    def noticed_by_speaker(self) -> TextAboutPeople | NothingNoticed:
        return self._aloud().noticed_by_speaker()

    def _aloud(self) -> _AloudToward:
        return _AloudToward(_ORDINARY_VOICE, self.to, "ので、その場に向けて言った。")


@final
@dataclass(frozen=True)
class Shout:
    to: PersonId | NoTarget | UnfoundListener = field(default_factory=NoTarget)

    def copresence_requirements(self) -> tuple[CopresenceRequirement, ...]:
        return self._aloud().copresence_requirements()

    def listener(self) -> PersonId | NoTarget:
        return self._aloud().listener()

    def voice_saying(self, speaker: PersonId, content: SpeechContent, learned: TextWithUnassignedPeople) -> Voice:
        return self._aloud().voice_saying(speaker, content, learned)

    def offered_steps(self, wording: ChoiceWording) -> tuple[OfferedStep, ...]:
        return self._aloud().offered_steps(wording)

    def ends_early_as(self, wording: ChoiceWording) -> DisplayName | None:
        return self._aloud().ends_early_as(wording)

    def calls_someone(self) -> bool:
        return isinstance(self.to, PersonId)

    def toward_unfound(self, listener: UnfoundListener) -> Shout:
        return Shout(listener)

    def noticed_by_speaker(self) -> TextAboutPeople | NothingNoticed:
        return self._aloud().noticed_by_speaker()

    def _aloud(self) -> _AloudToward:
        return _AloudToward(_SHOUT, self.to, "ので、その場に向けて叫んだ。")


def whisper_refused_toward(reach_written: object, listener: UnfoundListener) -> TextAboutPeople | None:
    # ささやきは相手にだけ届く話し方なので、相手が選べなければ話せない。外して読み直せないのはささやきだけ
    if reach_written != WHISPER:
        return None
    return listener.reason().followed_by(_literal("ので、ささやけなかった。"))


def _literal(text: str) -> TextAboutPeople:
    return TextWithUnassignedPeople.literal(text).about({})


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
