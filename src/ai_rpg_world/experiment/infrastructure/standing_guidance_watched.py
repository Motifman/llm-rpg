from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from typing import final

from ai_rpg_world.being.application.persona_text import PERSONA_HEADING

_HEADING = re.compile(r"(?m)^【([^】\n]+)】$")
_POINTED = re.compile(r"【([^】\n]+)】")
_BEFORE_PERSONA = f"\n【{PERSONA_HEADING}】\n"


def sections_pointed_but_absent(system: str, message: str, tool_texts: Iterable[str]) -> list[str]:
    """案内とツールの説明が【】で指すのに、送る文に無い節の見出し。"""
    pointed = {name for text in (system, *tool_texts) for name in _POINTED.findall(text)}
    return sorted(pointed - set(_HEADING.findall(f"{system}\n{message}")))


@final
class StandingGuidanceWatched:
    """案内の先頭 (人柄より前) が全員で同じで、システムプロンプトがターンをまたいで変わらないことを見る。変わると、キャッシュが切れる。"""

    def __init__(self) -> None:
        self._shared: str | None = None
        self._system_of: dict[str, str] = {}
        self._told: set[tuple[str, str]] = set()

    def changes_in(self, reader: str, system: str) -> Iterator[str]:
        """1 度変わると毎ターン変わり続けることが多いので、同じ人の同じ変わり方は最初の 1 回だけ返す。"""
        for how, where in self._changes(reader, system):
            if (reader, how) not in self._told:
                self._told.add((reader, how))
                yield how + where

    def _changes(self, reader: str, system: str) -> Iterator[tuple[str, str]]:
        shared, persona, _ = system.partition(_BEFORE_PERSONA)
        if not persona:
            yield f"案内に【{PERSONA_HEADING}】の節が無く、どこまでが全員で同じかを見られない", ""
        elif self._shared is None:
            self._shared = shared
        elif shared != self._shared:
            yield "案内の先頭が、ほかの人と違う: ", _first_difference(self._shared, shared)
        first = self._system_of.setdefault(reader, system)
        if system != first:
            yield "システムプロンプトが途中で変わった: ", _first_difference(first, system)


def _first_difference(before: str, after: str) -> str:
    old, new = before.split("\n"), after.split("\n")
    at = next((at for at, (one, other) in enumerate(zip(old, new)) if one != other), min(len(old), len(new)))
    return f"「{_line(old, at)}」と「{_line(new, at)}」"


def _line(lines: list[str], at: int) -> str:
    return lines[at][:60] if at < len(lines) else "(行が無い)"
