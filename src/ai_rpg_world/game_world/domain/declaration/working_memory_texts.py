from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.exception.game_world_exception import ValueOutOfRangeException


@final
@dataclass(frozen=True)
class WorkingMemoryTexts:
    """Being が毎ターンのプロンプトの枠に置く、世界の言葉の文。

    ``recent_events_preamble`` は【直近の出来事】の頭に置く一文、``closing`` は行動を選ばせる締めの一文。
    """

    recent_events_preamble: str
    closing: str

    def __post_init__(self) -> None:
        for name, text in (("recent_events_preamble", self.recent_events_preamble), ("closing", self.closing)):
            if not text.strip().endswith("。") or "{" in text:
                raise ValueOutOfRangeException(f"WorkingMemoryTexts.{name} must end a sentence, got {text!r}")
