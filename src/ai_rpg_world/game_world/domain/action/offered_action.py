from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import final

from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import PersonRef
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.value_object import DisplayName


@final
@dataclass(frozen=True)
class OfferedValue:
    name: str
    label: str
    hidden_as: str | None = None
    told_when_unused: str | None = None
    max_length: int | None = None
    listed: bool = False
    fixed_values: tuple[str, ...] = ()
    optional: bool = False
    listing_note: str = ""

    def told_left_out(self, means: DisplayName) -> str:
        return f"{self.name} を省くと{means.text}"


WHISPER = "ささやく"
ORDINARY_VOICE = "ふつうの声で話す"
SHOUT = "叫ぶ"
DESTINATION = OfferedValue("destination", "行き先")
SECTION_MOVE = OfferedValue("move", "出入り", listed=True)
TARGET = OfferedValue("target", "相手")
# 操作の相手には物も人も (モンスターも) 並ぶが、ラベルの「相手」だけでは人に限ると読めてしまう
INTERACTION_TARGET = OfferedValue(TARGET.name, TARGET.label, listing_note="(物も人も)")
HOW = OfferedValue("how", "操作", listed=True)
ATTACK_MONSTER_HOW = DisplayName("打ちかかる")
REACH = OfferedValue("reach", "届け方", fixed_values=(ORDINARY_VOICE, SHOUT, WHISPER))
LISTENER = OfferedValue("to", "相手")
CONTENT = OfferedValue("content", "中身")
ITEM = OfferedValue("item", "品物")
RECIPIENT = OfferedValue("to", "渡す相手")
DECISION = OfferedValue("decision", "決めごと", listed=True)
BALLOT = OfferedValue("choice", "選び先", listed=True)
INLINE_SPEECH_LEFT_UNSAID = "添えた一言は、誰にも言わなかった。"
SAY_INLINE = OfferedValue(
    "say_inline",
    "この行動をしながら発する一言 (任意、200 字以内)。書き方は【この世界の決まり】。",
    hidden_as="発言",
    told_when_unused=INLINE_SPEECH_LEFT_UNSAID,
    max_length=200,
    optional=True,
)
# 名乗りの一言は、別の話す行為にせず、名乗りの声に入れる (D2384-2)
INTRODUCTION_WORDS = OfferedValue(
    SAY_INLINE.name,
    "名乗りながら言う一言 (任意、200 字以内)。書き方は【この世界の決まり】。",
    hidden_as="発言",
    told_when_unused=INLINE_SPEECH_LEFT_UNSAID,
    max_length=200,
    optional=True,
)


_NAME_LIMIT = 64
_NAMES_TAKEN_BY_THE_CHOICE = frozenset({INTERACTION_TARGET.name, HOW.name, SAY_INLINE.name})


def offered_value_name_problems(name: str) -> tuple[str, ...]:
    # 引数の名前は、Being が選択肢を LLM のツールにするとき引数の名前になり、操作の道筋 (target → how) と
    # 行動しながらの一言と同じ段に並ぶ。
    if not (name.isascii() and name.isidentifier() and len(name) <= _NAME_LIMIT):
        return (f"argument {name!r} must be an ASCII identifier of up to {_NAME_LIMIT} characters",)
    if name in _NAMES_TAKEN_BY_THE_CHOICE:
        return (f"argument {name!r} is already used by the interact choice",)
    return ()


class ActionChoiceKind(Enum):
    TRAVEL_TO = ("travel_to", "行く", (DESTINATION, SAY_INLINE))
    SET_SUB_LOCATION = ("set_sub_location", "区画に出入りする", (SECTION_MOVE, SAY_INLINE))
    EXPLORE = ("explore", "探す", (SAY_INLINE,))
    INTERACT = ("interact", "操作する", (INTERACTION_TARGET, HOW, SAY_INLINE), True)
    WAIT = ("wait", "待つ", (SAY_INLINE,))
    SPEAK = ("speak", "話す", (REACH, LISTENER, CONTENT))
    INTRODUCE_SELF = ("introduce_self", "名乗る", (INTRODUCTION_WORDS,))
    USE_ITEM = ("use_item", "使う", (ITEM, SAY_INLINE))
    DROP_ITEM = ("drop_item", "置く", (ITEM, SAY_INLINE))
    PICKUP_ITEM = ("pickup_item", "拾う", (ITEM, SAY_INLINE))
    GIVE_ITEM = ("give_item", "渡す", (RECIPIENT, ITEM, SAY_INLINE))
    TEND_TO_PLAYER = ("tend_to_player", "介抱する", (TARGET, SAY_INLINE))
    VOTE = ("vote", "投票する", (DECISION, BALLOT, SAY_INLINE))
    HOLD_ITEM = ("hold_item", "手に持つ", (ITEM, SAY_INLINE))
    PUT_AWAY_ITEM = ("put_away_item", "しまう", (ITEM, SAY_INLINE))

    def __init__(
        self, choice_name: str, label: str, outline: tuple[OfferedValue, ...], takes_details: bool = False
    ) -> None:
        self.choice_name = choice_name
        self.label = label
        self.outline = outline
        self.takes_details = takes_details
        self.first_value = next((value for value in outline if not value.optional), None)

    @property
    def takes_inline_speech(self) -> bool:
        return SAY_INLINE in self.outline

    def built_in_kinds(self) -> tuple[ActionKind, ...]:
        return _BUILT_IN_KINDS[self]


# 「操作する」には作者の操作とモンスターを襲うことが入る。作者の操作は段階が種類のほかに名前でも許すので、種類だけでは照らさない
_BUILT_IN_KINDS: dict[ActionChoiceKind, tuple[ActionKind, ...]] = {
    ActionChoiceKind.TRAVEL_TO: (ActionKind.TRAVEL,),
    ActionChoiceKind.SET_SUB_LOCATION: (ActionKind.ENTER_SECTION, ActionKind.LEAVE_SECTION),
    ActionChoiceKind.EXPLORE: (ActionKind.SEARCH,),
    ActionChoiceKind.INTERACT: (),
    ActionChoiceKind.WAIT: (ActionKind.WAIT,),
    ActionChoiceKind.SPEAK: (ActionKind.SPEAK,),
    ActionChoiceKind.INTRODUCE_SELF: (ActionKind.INTRODUCE_SELF,),
    ActionChoiceKind.USE_ITEM: (ActionKind.USE_ITEM,),
    ActionChoiceKind.DROP_ITEM: (ActionKind.DROP,),
    ActionChoiceKind.PICKUP_ITEM: (ActionKind.PICK_UP,),
    ActionChoiceKind.GIVE_ITEM: (ActionKind.HAND_OVER,),
    ActionChoiceKind.TEND_TO_PLAYER: (ActionKind.TEND,),
    ActionChoiceKind.VOTE: (ActionKind.CAST_BALLOT,),
    ActionChoiceKind.HOLD_ITEM: (ActionKind.HOLD,),
    ActionChoiceKind.PUT_AWAY_ITEM: (ActionKind.PUT_AWAY,),
}


@final
@dataclass(frozen=True)
class NotAnItem:
    pass


@final
@dataclass(frozen=True)
class OfferedStep:
    value: OfferedValue
    candidate: DisplayName | PersonRef
    item: ItemInstanceId | NotAnItem = NotAnItem()
    shown_under: DisplayName | None = None
    note: str | None = None


@final
@dataclass(frozen=True)
class OfferedItemPick:
    value: OfferedValue
    items: tuple[OfferedStep, ...]
    writes: DisplayName


@final
@dataclass(frozen=True)
class OfferedFreeText:
    value: OfferedValue
    writes: DisplayName | None = None


OfferedInput = OfferedFreeText | OfferedItemPick


@final
@dataclass(frozen=True)
class OfferedAction:
    """``ends_early_as`` は、道筋の最後の段より後の引数を省いてよいときの、省いたことの意味 (例: 棄権)。"""

    kind: ActionChoiceKind
    steps: tuple[OfferedStep, ...] = ()
    inputs: tuple[OfferedInput, ...] = ()
    ends_early_as: DisplayName | None = None

    def with_note(self, note: str) -> OfferedAction:
        if not self.steps:
            return self
        *before, last = self.steps
        return replace(self, steps=(*before, replace(last, note=note)))
