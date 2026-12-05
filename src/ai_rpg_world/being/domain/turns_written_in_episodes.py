from __future__ import annotations

from dataclasses import dataclass

from ai_rpg_world.domain.being.exception.being_exceptions import ShortTermMemoryValidationException


def _turn(value: object, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ShortTermMemoryValidationException(f"{name} must be int >= 0 (got {value!r})")
    return value


@dataclass(frozen=True)
class TurnSpan:
    first_turn: int
    until_turn: int

    def __post_init__(self) -> None:
        if _turn(self.first_turn, "first_turn") > _turn(self.until_turn, "until_turn"):
            raise ShortTermMemoryValidationException(
                f"a span must not end before it starts: {self.first_turn}..{self.until_turn}"
            )

    def overlaps(self, other: TurnSpan) -> bool:
        return self.first_turn <= other.until_turn and other.first_turn <= self.until_turn

    def touches(self, other: TurnSpan) -> bool:
        return self.first_turn <= other.until_turn + 1 and other.first_turn <= self.until_turn + 1


@dataclass(frozen=True)
class TurnsWrittenInEpisodes:
    """エピソードに書いたターンの範囲。書いた所の最後のターンだけでは、いきさつに畳まれて書けずに外れた範囲と、書いた範囲を見分けられない (design_decisions D2417)。"""

    spans: tuple[TurnSpan, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.spans, tuple) or not all(isinstance(s, TurnSpan) for s in self.spans):
            raise ShortTermMemoryValidationException("spans must be a tuple of TurnSpan")
        for earlier, later in zip(self.spans, self.spans[1:]):
            if later.first_turn <= earlier.until_turn + 1:
                raise ShortTermMemoryValidationException("spans must be in turn order, apart from each other")

    @classmethod
    def up_to(cls, until_turn: int) -> TurnsWrittenInEpisodes:
        return cls((TurnSpan(first_turn=0, until_turn=until_turn),))

    @property
    def until_turn(self) -> int | None:
        return self.spans[-1].until_turn if self.spans else None

    def is_empty(self) -> bool:
        return not self.spans

    def overlaps(self, span: TurnSpan) -> bool:
        return any(written.overlaps(span) for written in self.spans)

    def with_span(self, span: TurnSpan) -> TurnsWrittenInEpisodes:
        merged = span
        kept: list[TurnSpan] = []
        for written in self.spans:
            if written.touches(merged):
                merged = TurnSpan(
                    first_turn=min(written.first_turn, merged.first_turn),
                    until_turn=max(written.until_turn, merged.until_turn),
                )
            else:
                kept.append(written)
        return TurnsWrittenInEpisodes(tuple(sorted((*kept, merged), key=lambda s: s.first_turn)))


__all__ = ["TurnSpan", "TurnsWrittenInEpisodes"]
