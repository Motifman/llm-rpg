from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Protocol, TypeVar, final

from typing_extensions import Self

from ai_rpg_world.being.contract import AgentMove, JsonValue, TextWithPeople
from ai_rpg_world.game_world.domain.action.action_arguments import TextArgumentValue
from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
from ai_rpg_world.game_world.domain.action.action_entrances import ActionEntrances
from ai_rpg_world.game_world.domain.action.available_actions import AvailableActions, HiddenAction, NotInThisStage
from ai_rpg_world.game_world.domain.action.built_in_attempts import SpeechAttempt
from ai_rpg_world.game_world.domain.action.choice_wording import ChoiceWording
from ai_rpg_world.game_world.domain.action.choices_at_one_step import ChoicesAtOneStep
from ai_rpg_world.game_world.domain.action.common_rule_refusal import NotAllowedInThisStage
from ai_rpg_world.game_world.domain.action.offered_action import (
    INLINE_SPEECH_LEFT_UNSAID,
    LISTENER,
    REACH,
    SAY_INLINE,
    ActionChoiceKind,
    NotAnItem,
    OfferedAction,
    OfferedFreeText,
    OfferedInput,
    OfferedItemPick,
    OfferedStep,
)
from ai_rpg_world.game_world.domain.action.speech import OrdinaryVoice, SpeechContent, whisper_refused_toward
from ai_rpg_world.game_world.domain.action.unfound_listener import UnfoundListener
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import PersonRef, TextAboutPeople
from ai_rpg_world.game_world.domain.people.person_handle import PersonHandle
from ai_rpg_world.game_world.domain.people.text_with_assigned_people import TextWithAssignedPeople
from ai_rpg_world.game_world.domain.people.text_with_unassigned_people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId


class ReplyToAttempt(Protocol):
    def succeeded(self) -> bool: ...

    def summary_texts(self) -> tuple[TextAboutPeople, ...]: ...

    def warned(self, warnings: tuple[str, ...]) -> Self: ...

    def after_saying(self, said: tuple[TextAboutPeople, ...]) -> Self: ...


_Reply = TypeVar("_Reply", bound=ReplyToAttempt)
_ChosenValue = TextArgumentValue | ItemInstanceId


@final
@dataclass(frozen=True)
class _Elsewhere:
    by_text: Mapping[str, ActionChoiceKind]
    by_step: Mapping[tuple[str, str], ActionChoiceKind]


@final
@dataclass(frozen=True)
class ChosenActionAttempts:
    main: ActionAttempt
    inline_speech: tuple[SpeechAttempt, ...] = ()
    warnings: tuple[str, ...] = ()
    told_if_refused: tuple[str, ...] = ()

    def entered_through(self, entrances: ActionEntrances[_Reply]) -> _Reply:
        # 主の行為で居場所や姿が変わる前に、選んだ場所で言う (D2690)
        speeches = [s.entered_through(entrances) for s in self.inline_speech]
        said = [speech for speech in speeches if speech.succeeded()]
        warnings = (*self.warnings, INLINE_SPEECH_LEFT_UNSAID) if len(said) < len(speeches) else self.warnings
        words = tuple(text for speech in said for text in speech.summary_texts())
        reply = self.main.entered_through(entrances).after_saying(words)
        return reply.warned(warnings if reply.succeeded() else (*warnings, *self.told_if_refused))


@final
@dataclass(frozen=True)
class MisfitChosenAction:
    text: str | TextWithPeople
    summary: str

    def entered_through(self, entrances: ActionEntrances[_Reply]) -> _Reply:
        return entrances.misfit(self.text, self.summary)


@final
@dataclass(frozen=True)
class _Misfit:
    text: str | TextWithPeople


@final
@dataclass(frozen=True)
class _Chosen:
    attempt: ActionAttempt
    warnings: tuple[str, ...]
    told_if_refused: tuple[str, ...]


@final
class ChosenActionReading:
    def __init__(
        self,
        actor: PersonId,
        offers: tuple[tuple[ActionAttempt, OfferedAction], ...],
        wording: ChoiceWording,
        set_aside: tuple[ActionAttempt, ...] = (),
        hidden: tuple[tuple[HiddenAction, OfferedAction], ...] = (),
    ) -> None:
        self._actor = actor
        self._offers = offers
        self._wording = wording
        self._set_aside = set_aside
        self._hidden = tuple((offered, action.reason) for action, offered in hidden if not action.known_to_actor)
        self._known = tuple((offered, action.reason) for action, offered in hidden if action.known_to_actor)
        self._hidden_offers = tuple((action.attempt, offered) for action, offered in hidden)

    @classmethod
    def of(cls, actor: PersonId, available: AvailableActions, wording: ChoiceWording) -> ChosenActionReading:
        offers = tuple((action.attempt, action.attempt.offered_as(wording)) for action in available.actions)
        set_aside = tuple(action.attempt for action in available.actions if isinstance(action.standing, NotInThisStage))
        hidden = tuple((action, action.attempt.offered_as(wording)) for action in available.hidden)
        return cls(actor, offers, wording, set_aside, hidden)

    def attempts_for(self, move: AgentMove) -> ChosenActionAttempts | MisfitChosenAction:
        chosen = self._chosen_by(move)
        said = move.arguments.get(SAY_INLINE.name)
        if isinstance(chosen, MisfitChosenAction) and isinstance(said, str) and said.strip():
            return replace(chosen, text=_followed_by(chosen.text, INLINE_SPEECH_LEFT_UNSAID))
        return chosen

    def _chosen_by(self, move: AgentMove) -> ChosenActionAttempts | MisfitChosenAction:
        kind = next((kind for kind in ActionChoiceKind if kind.choice_name == move.tool_name), None)
        if kind is None:
            return MisfitChosenAction(f"「{move.tool_name}」という行動は無かった。", f"「{move.tool_name}」を選んだ")
        offers = [(attempt, offered) for attempt, offered in self._offers if offered.kind is kind]
        read = self._read(kind, offers, move.arguments)
        if isinstance(read, _Misfit):
            hidden = [(attempt, offered) for attempt, offered in self._hidden_offers if offered.kind is kind]
            return MisfitChosenAction(read.text, _misfit_summary(kind, [*offers, *hidden], move.arguments))
        return read

    def _read(
        self,
        kind: ActionChoiceKind,
        offers: list[tuple[ActionAttempt, OfferedAction]],
        arguments: Mapping[str, JsonValue],
    ) -> ChosenActionAttempts | _Misfit:
        inline_speech = self._inline_speech(kind, arguments.get(SAY_INLINE.name))
        if isinstance(inline_speech, _Misfit):
            return inline_speech
        stage = self._wording.facts.world_stage().declaration_in(self._wording.facts.nouns())
        if not offers:
            refused = stage.refusal_of_every(kind.built_in_kinds())
            if refused is not None:
                return self._told(refused)
            return self._told_hidden(kind, [], arguments) or _Misfit(f"「{kind.label}」で選べるものは無かった。")
        unfound = self._unfound_listener(kind, offers, arguments.get(LISTENER.name))
        if unfound is None:
            chosen = _chosen(kind, offers, arguments, self._elsewhere(kind))
        else:
            chosen = self._chosen_toward_unfound(kind, offers, arguments, unfound)
        listed = [offer for offer in offers if offer[0] not in self._set_aside]
        # 段階が並べない候補を、書き違えの案内で「選べる」と言わない
        if isinstance(chosen, _Misfit) and not listed:
            refused = offers[0][0].refusal_in(stage)
            return chosen if refused is None else self._told(refused)
        if isinstance(chosen, _Misfit) and listed and len(listed) < len(offers) and unfound is None:
            chosen = _chosen(kind, listed, arguments, self._elsewhere(kind))
        if isinstance(chosen, _Misfit):
            return self._told_hidden(kind, listed, arguments) or chosen
        return ChosenActionAttempts(chosen.attempt, inline_speech, chosen.warnings, chosen.told_if_refused)

    def _unfound_listener(
        self, kind: ActionChoiceKind, offers: list[tuple[ActionAttempt, OfferedAction]], given: JsonValue
    ) -> UnfoundListener | None:
        written = _listener_written_as(given)
        if LISTENER not in kind.outline or written is None:
            return None
        offered = frozenset(
            step.candidate.handle
            for _, offered in offers
            for step in offered.steps
            if step.value == LISTENER and isinstance(step.candidate, PersonRef)
        )
        return self._wording.listener_not_offered(written, offered)

    def _chosen_toward_unfound(
        self,
        kind: ActionChoiceKind,
        offers: list[tuple[ActionAttempt, OfferedAction]],
        arguments: Mapping[str, JsonValue],
        unfound: UnfoundListener,
    ) -> _Chosen | _Misfit:
        without_listener = {name: value for name, value in arguments.items() if name != LISTENER.name}
        chosen = _chosen(kind, offers, without_listener, self._elsewhere(kind))
        if not isinstance(chosen, _Misfit):
            return replace(chosen, attempt=chosen.attempt.toward_unfound_listener(unfound))
        refusal = whisper_refused_toward(arguments.get(REACH.name), unfound)
        if refusal is None:
            return chosen
        return _Misfit(refusal.seen_by(self._wording.people).for_being())

    def _told_hidden(
        self,
        kind: ActionChoiceKind,
        listed: list[tuple[ActionAttempt, OfferedAction]],
        arguments: Mapping[str, JsonValue],
    ) -> _Misfit | None:
        opening = self._known_reason(kind, listed, arguments) or self._told_by_name(kind, listed, arguments)
        if opening is None:
            return None
        if not listed:
            return _Misfit(opening.for_being())
        depth = max(_picked_steps(offered.steps, arguments) for _, offered in listed)
        reachable = [offered for _, offered in listed if _picked_steps(offered.steps, arguments) == depth]
        if any(depth >= len(offered.steps) for offered in reachable):
            return _Misfit(opening.for_being())
        step = reachable[0].steps[depth].value
        return _Misfit(
            ChoicesAtOneStep.among(step, (offered.steps[depth] for offered in reachable)).told_after(opening)
        )

    def _known_reason(
        self,
        kind: ActionChoiceKind,
        listed: list[tuple[ActionAttempt, OfferedAction]],
        arguments: Mapping[str, JsonValue],
    ) -> TextWithAssignedPeople | None:
        reasons = [
            reason
            for offered, reason in self._known
            if offered.kind is kind and (not listed or _picks_first_step(offered, arguments))
        ]
        if not reasons or any(reason != reasons[0] for reason in reasons):
            return None
        return reasons[0].seen_by(self._wording.people)

    def _told_by_name(
        self,
        kind: ActionChoiceKind,
        listed: list[tuple[ActionAttempt, OfferedAction]],
        arguments: Mapping[str, JsonValue],
    ) -> TextWithAssignedPeople | None:
        # 伏せた操作の名前は、本人が書いたときにだけ文に戻す。並べていない操作を教えると、伏せた意味が無くなる
        hidden = [(offered, reason) for offered, reason in self._hidden if offered.kind is kind]
        exact = next(
            ((offered, reason) for offered, reason in hidden if _picks_every_step(offered.steps, arguments)), None
        )
        if exact is not None:
            offered, reason = exact
            opening = _named_steps(offered.steps).followed_by(_literal("は、いまできなかった。"))
            reasons = [reason]
        else:
            named = [(offered, reason) for offered, reason in hidden if _picks_first_step(offered, arguments)]
            if not named or any(_picks_first_step(offered, arguments) for _, offered in listed):
                return None
            opening = _named_steps(named[0][0].steps[:1]).followed_by(_literal("には、いまできる操作が無かった。"))
            reasons = [reason for _, reason in named]
        # 理由が分かれると、どれがどの伏せた操作の理由かを言えないので、名前だけを返す (古い run と同じ)
        if all(reason == reasons[0] for reason in reasons):
            opening = opening.followed_by(reasons[0].seen_by(self._wording.people))
        return opening

    def _told(self, refusal: NotAllowedInThisStage) -> _Misfit:
        text = self._wording.design.refusal_texts.common_rule_text(refusal, self._actor)
        return _Misfit(text.seen_by(self._wording.people).for_being())

    def _elsewhere(self, kind: ActionChoiceKind) -> _Elsewhere:
        # 品物の名前は使う・置く・しまうなど多くの行動に並ぶので、どの道具かを言っても直し方にならない
        names = [
            (step.value.name, step.candidate.text, offered.kind)
            for attempt, offered in self._offers
            if attempt not in self._set_aside
            for step in offered.steps
            if isinstance(step.candidate, DisplayName) and isinstance(step.item, NotAnItem)
        ]
        own = {text for _, text, of_kind in names if of_kind is kind}
        return _Elsewhere(
            by_text={text: of_kind for _, text, of_kind in names if text not in own},
            by_step={(name, text): of_kind for name, text, of_kind in names if text not in own},
        )

    def _inline_speech(self, kind: ActionChoiceKind, said: JsonValue) -> tuple[SpeechAttempt, ...] | _Misfit:
        if said is None or (isinstance(said, str) and not said.strip()) or not kind.takes_inline_speech:
            return ()
        if not isinstance(said, str):
            return _Misfit("添える一言が文字になっていなかった。")
        return (SpeechAttempt(self._actor, OrdinaryVoice(), SpeechContent(said)),)


def _chosen(
    kind: ActionChoiceKind,
    offers: list[tuple[ActionAttempt, OfferedAction]],
    arguments: Mapping[str, JsonValue],
    elsewhere: _Elsewhere,
) -> _Chosen | _Misfit:
    # 同じ名前の品物は 1 つの候補なので、世界が並べた順で先のもの (古いもの) を使う (D2226)。
    # 途中で止める道筋 (棄権) は、その先まで書いた道筋 (人への票) にも当たるので、長い道筋を先に当てる。
    picked = [(attempt, offered) for attempt, offered in offers if _picks_every_step(offered.steps, arguments)]
    if not picked:
        return _Misfit(_unpicked(kind, offers, arguments, elsewhere))
    chosen = max(picked, key=lambda offer: len(offer[1].steps))
    attempt, offered = chosen
    # 一言を添えない行動 (話す) の一言は、ほかの余計な引数と同じく使わずに警告する
    inline = (SAY_INLINE.name,) if kind.takes_inline_speech else ()
    read = {*inline, *(step.value.name for step in offered.steps), *(i.value.name for i in offered.inputs)}
    unread = sorted(name for name, value in arguments.items() if name not in read and not _left_blank(value))
    # 途中で止まる道筋に当たっても、その先の段の値が書かれていれば、選び間違えた候補として断る
    stops_at = len(offered.steps)
    longer = [
        offer
        for offer in offers
        if len(offer[1].steps) > stops_at and _picks_every_step(offer[1].steps[:stops_at], arguments)
    ]
    if longer and any(name in {s.value.name for _, o in longer for s in o.steps} for name in unread):
        return _Misfit(_unpicked(kind, longer, arguments, elsewhere, offered.ends_early_as))
    misfit = _misfit_among_unread(kind, offered, unread, arguments, elsewhere)
    if misfit is not None:
        return misfit
    values: dict[str, _ChosenValue] = {}
    for offered_input in offered.inputs:
        given = arguments.get(offered_input.value.name)
        if offered_input.value.optional and _left_blank(given):
            continue
        value = _chosen_input(offered_input, given)
        if isinstance(value, _Misfit):
            return value
        values[offered_input.value.name] = value
    told_if_refused = tuple(
        i.value.told_when_unused
        for i in offered.inputs
        if i.value.name in values and i.value.told_when_unused is not None
    )
    return _Chosen(attempt.chosen_with(values), _unused_warnings(kind, offered, unread), told_if_refused)


def _listener_written_as(given: JsonValue) -> PersonHandle | str | None:
    if isinstance(given, str) and given.strip():
        return given
    if isinstance(given, Mapping):
        handle = given.get("person")
        if isinstance(handle, int) and not isinstance(handle, bool) and handle >= 0:
            return PersonHandle(handle)
    return None


def _misfit_summary(
    kind: ActionChoiceKind, offers: list[tuple[ActionAttempt, OfferedAction]], arguments: Mapping[str, JsonValue]
) -> str:
    # 人の段は内部の番号で書き、自由に書いた文は選んだものではないので、人でない段と品物の名前だけを要約に戻す
    chosen_names = {
        step.value.name for _, offered in offers for step in offered.steps if not isinstance(step.candidate, PersonRef)
    } | {pick.value.name for _, offered in offers for pick in offered.inputs if isinstance(pick, OfferedItemPick)}
    values = [
        value for name, value in arguments.items() if name in chosen_names and isinstance(value, str) and value.strip()
    ]
    if not values:
        return f"「{kind.label}」を選んだ"
    return f"「{kind.label}」で" + "".join(f"「{value}」" for value in values) + "を選んだ"


def _followed_by(text: str | TextWithPeople, sentence: str) -> str | TextWithPeople:
    return replace(text, template=text.template + sentence) if isinstance(text, TextWithPeople) else text + sentence


def _left_blank(value: JsonValue) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _picks_first_step(offered: OfferedAction, arguments: Mapping[str, JsonValue]) -> bool:
    return bool(offered.steps) and _picks(offered.steps[0], arguments.get(offered.steps[0].value.name))


def _literal(text: str) -> TextWithAssignedPeople:
    return TextWithUnassignedPeople.literal(text).assign({})


def _named_steps(steps: tuple[OfferedStep, ...]) -> TextWithAssignedPeople:
    text = _literal("")
    for index, step in enumerate(steps):
        if index:
            text = text.followed_by(_literal("に"))
        if isinstance(step.candidate, PersonRef):
            key = f"chosen{index}"
            text = text.followed_by(TextWithUnassignedPeople(f"「{{{key}}}」").assign({key: step.candidate}))
        else:
            text = text.followed_by(_literal(f"「{step.candidate.text}」"))
    return text


def _picks_every_step(steps: tuple[OfferedStep, ...], arguments: Mapping[str, JsonValue]) -> bool:
    return _picked_steps(steps, arguments) == len(steps)


def _picked_steps(steps: tuple[OfferedStep, ...], arguments: Mapping[str, JsonValue]) -> int:
    picked = 0
    for step in steps:
        if not _picks(step, arguments.get(step.value.name)):
            break
        picked += 1
    return picked


def _picks(step: OfferedStep, given: JsonValue) -> bool:
    if isinstance(step.candidate, PersonRef):
        return isinstance(given, Mapping) and given.get("person") == step.candidate.handle.value
    return given == step.candidate.text


def _unpicked(
    kind: ActionChoiceKind,
    offers: list[tuple[ActionAttempt, OfferedAction]],
    arguments: Mapping[str, JsonValue],
    elsewhere: _Elsewhere,
    left_out_means: DisplayName | None = None,
) -> str | TextWithPeople:
    depth = max(_picked_steps(offered.steps, arguments) for _, offered in offers)
    reachable = [offered for _, offered in offers if _picked_steps(offered.steps, arguments) == depth]
    step = reachable[0].steps[depth]
    given = arguments.get(step.value.name)
    candidates = [offered.steps[depth].candidate for offered in reachable]
    if given is None:
        opening = f"「{kind.label}」の「{step.value.label}」を選んでいなかった。"
    # 人の印は内部の番号なので、選び間違えた値を文に戻さない。人しか並ばない段に書いた文字も、人の名前として戻さない。
    elif isinstance(given, Mapping) or all(isinstance(candidate, PersonRef) for candidate in candidates):
        opening = f"「{step.value.label}」に選んだ人は選べなかった。"
    elif isinstance(given, str):
        opening = f"「{given}」は選べなかった。"
    else:
        opening = f"「{step.value.label}」に選んだものは選べなかった。"
    # 自由に書く値 (話す中身など) は、たまたまほかの候補と同じ文字でも選び間違いではない
    step_names = dict.fromkeys(offered_step.value.name for _, offered in offers for offered_step in offered.steps)
    misplaced = next(
        (
            written
            for name in step_names
            if isinstance(written := arguments.get(name), str) and written in elsewhere.by_text
        ),
        None,
    )
    if misplaced is None:
        return ChoicesAtOneStep.among(
            step.value, (offered.steps[depth] for offered in reachable), left_out_means
        ).told_after(opening)
    other = elsewhere.by_text[misplaced]
    guide = f"「{misplaced}」は「{kind.label}」ではなく「{other.label}」({other.choice_name}) で選ぶ。"
    return guide if misplaced == given else opening + guide


def _misfit_among_unread(
    kind: ActionChoiceKind,
    offered: OfferedAction,
    unread: list[str],
    arguments: Mapping[str, JsonValue],
    elsewhere: _Elsewhere,
) -> _Misfit | None:
    # 行動の段なのにどの道筋にも無いのは、その段に選べる候補がいまは無いとき。選び間違いなので通さない
    step_without_choices = next((value for value in kind.outline if value.name in unread), None)
    if step_without_choices is not None:
        return _Misfit(ChoicesAtOneStep(step_without_choices, (), offered.ends_early_as).told_after(""))
    # ほかの行動の段に、その段の候補を書いたのは、行動そのものを取り違えている。通すと意図と違う行動が起きる。
    # 値だけで見ると、注釈にたまたま場所の名前を書いた引数まで取り違えとして断ってしまう
    misplaced = next(
        (
            ((name, written), elsewhere.by_step[(name, written)])
            for name in unread
            if isinstance(written := arguments.get(name), str) and (name, written) in elsewhere.by_step
        ),
        None,
    )
    if misplaced is None:
        return None
    (_, written), other = misplaced
    return _Misfit(f"「{written}」は「{kind.label}」ではなく「{other.label}」({other.choice_name}) で選ぶ。")


def _unused_warnings(kind: ActionChoiceKind, offered: OfferedAction, unread: list[str]) -> tuple[str, ...]:
    # 黙って捨てると、エージェントは伝えたつもりのことが起きなかったと気づけない
    if not unread:
        return ()
    # 操作する相手と操作を選ぶ行動では、書ける引数が操作ごとに違うので、どの操作かを言う
    named = [step.candidate.text for step in offered.steps if isinstance(step.candidate, DisplayName)]
    act = f"「{kind.label}」" + (f"の「{named[-1]}」" if kind.takes_details and named else "")
    names = "".join(f"「{name}」" for name in unread)
    return (f"{act}では{names}を指定できないので、使わなかった。",)


def _chosen_input(offered: OfferedInput, given: JsonValue) -> _ChosenValue | _Misfit:
    if isinstance(offered, OfferedFreeText):
        if not isinstance(given, str) or not given.strip():
            return _Misfit(f"「{offered.value.label}」に書く文字が無かった。")
        return TextArgumentValue(given)
    item = next(
        (step.item for step in offered.items if _picks(step, given) and isinstance(step.item, ItemInstanceId)), None
    )
    if item is None:
        choices = ChoicesAtOneStep.among(offered.value, offered.items)
        if isinstance(given, str):
            return _Misfit(choices.told_after(f"「{given}」は選べなかった。"))
        return _Misfit(choices.told_after(f"「{offered.value.label}」の品物を名前で選んでいなかった。"))
    return item
