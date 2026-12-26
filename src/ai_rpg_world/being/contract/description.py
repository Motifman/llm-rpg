"""環境が自分の言葉で書いた説明文と、それを渡す 2 つの並び。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from ai_rpg_world.being.contract.errors import ContractViolation, require_text
from ai_rpg_world.being.contract.text_with_people import TextWithPeople


@dataclass(frozen=True, kw_only=True)
class Description:
    """``heading`` は【】で囲まない語。囲むのは、Being が文にするときの書き方。

    Being は中身を読まず、どの並びで届いたかだけで置き場所を決める。
    人の名前は ``TextWithPeople`` の人の穴で渡し、呼び名は Being が決める (D1928)。
    """

    heading: str
    text: str | TextWithPeople

    def __post_init__(self) -> None:
        require_text(self.heading, "heading")
        if not isinstance(self.text, TextWithPeople):
            require_text(self.text, "text")
        if any(c in self.heading for c in "【】\n"):
            raise ContractViolation("heading must not contain brackets or line breaks")

    def text_without_people(self) -> str:
        if isinstance(self.text, TextWithPeople):
            raise ContractViolation(
                "a description with people placeholders cannot be read as text before the people are filled in"
            )
        return self.text


def _descriptions(items: Sequence[Description]) -> tuple[Description, ...]:
    descriptions = tuple(items)
    if not all(isinstance(d, Description) for d in descriptions):
        raise ContractViolation("descriptions must be Description items")
    headings = [d.heading for d in descriptions]
    repeated = sorted({h for h in headings if headings.count(h) > 1})
    if repeated:
        raise ContractViolation(f"descriptions must not repeat a heading: {repeated}")
    return descriptions


@dataclass(frozen=True)
class Orientation:
    """入るときに 1 回受け取る案内。世界の前提、場所の造り、環境の決まりなど。"""

    descriptions: Sequence[Description] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        object.__setattr__(self, "descriptions", _descriptions(self.descriptions))


@dataclass(frozen=True, kw_only=True)
class Here:
    """今いる場所の区画。``text`` は現在地の行より下の本文 (雰囲気、接続先、物など)。

    現在地の行は Being が書く。初めて訪れたかは Being の記憶から決まるため。``place`` はその鍵になる。
    ``ways_out`` は本文の接続先に書いた行き先の名前。Being はこれで、歩いて来た道かを見分ける。
    """

    place: str
    heading: str
    text: str | TextWithPeople
    ways_out: tuple[str, ...]

    def __post_init__(self) -> None:
        require_text(self.place, "place")
        if not isinstance(self.ways_out, tuple):
            raise ContractViolation("ways_out must be a tuple")
        for name in self.ways_out:
            require_text(name, "ways_out")
        Description(heading=self.heading, text=self.text)


@dataclass(frozen=True)
class Scene:
    """毎ターン置き換わる、今見えている場面。

    ``descriptions`` は今見えているもの (現在地と周囲、選べる対象)。``notices`` は場面に付く
    知らせ (進行中の異常、時間の経過など) で、Being は行動を選ぶ直前に読む位置に置く。
    見出しは 2 つの並びを通して重ならない。
    """

    descriptions: Sequence[Description] = field(default_factory=tuple)
    notices: Sequence[Description] = field(default_factory=tuple)
    here: Here | None = None

    def __post_init__(self) -> None:
        descriptions = _descriptions(self.descriptions)
        notices = _descriptions(self.notices)
        if self.here is not None and not isinstance(self.here, Here):
            raise ContractViolation("here must be Here or None")
        here = () if self.here is None else (Description(heading=self.here.heading, text=self.here.text),)
        _descriptions((*here, *descriptions, *notices))
        object.__setattr__(self, "descriptions", descriptions)
        object.__setattr__(self, "notices", notices)
