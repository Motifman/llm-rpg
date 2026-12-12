from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.value_object import FlagId


@final
@dataclass(frozen=True)
class FlagDeclaration:
    flag_id: FlagId
    initially_raised: bool
