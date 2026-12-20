from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import final

from ai_rpg_world.game_world.domain.perception.perception_senses import PerceptionSenses
from ai_rpg_world.game_world.domain.perception.stimulus import Stimulus
from ai_rpg_world.game_world.domain.sound import NoMonsterListening, SoundsThisTick


@final
class StimuliInDeliveryOrder:
    def __init__(self, stimuli: Iterable[Stimulus]) -> None:
        self._stimuli = tuple(sorted(stimuli, key=lambda stimulus: stimulus.delivery_rank()))

    def __iter__(self) -> Iterator[Stimulus]:
        return iter(self._stimuli)

    def leave_sounds_in(self, sounds: SoundsThisTick | NoMonsterListening, senses: PerceptionSenses) -> None:
        # モンスターは同じ大きさの音なら先に書かれた方へ向かうので、書く順もイベントの出た順に任せない (D2553)
        for stimulus in self._stimuli:
            stimulus.leave_sound_in(sounds, senses)
