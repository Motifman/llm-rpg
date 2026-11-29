from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.exception.game_world_exception import ValueOutOfRangeException


@final
@dataclass(frozen=True)
class WorkingMemoryTexts:
    recent_events_preamble: str
    closing: str

    def __post_init__(self) -> None:
        for name, text in (("recent_events_preamble", self.recent_events_preamble), ("closing", self.closing)):
            if not text.strip().endswith("。") or "{" in text:
                raise ValueOutOfRangeException(f"WorkingMemoryTexts.{name} must end a sentence, got {text!r}")
