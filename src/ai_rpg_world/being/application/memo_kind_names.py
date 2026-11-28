"""メモの種類を、本人に見せる文で何と呼ぶか。【メモ】の見出し、書き方の説明、断った理由で同じ呼び名にする。"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from ai_rpg_world.being.domain.memo_book import MemoKind

MEMO_KIND_NAMES: Mapping[MemoKind, str] = MappingProxyType(
    {MemoKind.TODO: "やること", MemoKind.FACT: "分かったこと", MemoKind.PERSON: "人について"}
)

__all__ = ["MEMO_KIND_NAMES"]
