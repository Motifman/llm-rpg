from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.exception.display_text_exception import (
    BlankDisplayNameException,
    MultilineDisplayNameException,
)


@final
@dataclass(frozen=True)
class DisplayName:
    text: str

    def __post_init__(self) -> None:
        if not isinstance(self.text, str) or not self.text.strip():
            raise BlankDisplayNameException(f"DisplayName must be non-blank, got {self.text!r}")
        if self.text.splitlines() != [self.text]:
            raise MultilineDisplayNameException(f"DisplayName must be a single line, got {self.text!r}")

    def is_called_in(self, words: str) -> bool:
        # 語の切れ目が取りにくいので、名前の端と同じ文字種が前後に続くときは、長い語の一部とみなす (「ハルカ」に「ハル」は無い)
        name = self.text
        start = words.find(name)
        while start != -1:
            end = start + len(name)
            before = words[start - 1] if start > 0 else ""
            after = words[end] if end < len(words) else ""
            if not _same_kind(before, name[0]) and not _same_kind(after, name[-1]):
                return True
            start = words.find(name, start + 1)
        return False


def _same_kind(neighbour: str, edge: str) -> bool:
    kind = _kind_of(neighbour)
    return kind is not None and kind == _kind_of(edge)


def _kind_of(letter: str) -> str | None:
    if not letter:
        return None
    code = ord(letter)
    if 0x3041 <= code <= 0x309F:
        return "hiragana"
    if 0x30A0 <= code <= 0x30FF or 0x31F0 <= code <= 0x31FF or 0xFF66 <= code <= 0xFF9F:
        return "katakana"
    if 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF or letter == "々":
        return "kanji"
    if (letter.isascii() and letter.isalpha()) or 0xFF21 <= code <= 0xFF5A:
        return "latin"
    if letter.isdigit():
        return "digit"
    return None
