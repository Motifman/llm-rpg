from __future__ import annotations

from enum import IntEnum, auto
from typing import final


@final
class StimulusKindInDeliveryOrder(IntEnum):
    # 書いた順に届ける。作者の文を先にするのは、後ろの重ねて届ける刺激が 1 人 1 つの枠を先に埋めて、作者の文を落とさないため (#2553)
    ACT_OR_HAPPENING = auto()
    PERSON_TELEPORTED_IN = auto()
    PERSON_WALKED_IN = auto()
    MONSTER_FLED = auto()
    MONSTER_DIED = auto()
    PERSON_FELL = auto()
    PERSON_DIED_AFTER_FALLING = auto()
    PERSON_DIED_ON_THE_SPOT = auto()
    OWN_DEATH = auto()
    ITEM_RECEIVED = auto()
    STATUS_EFFECT_ENDED = auto()
    STATUS_EFFECT_BEGAN = auto()
    BALLOT_CAST = auto()
    BALLOT_RETURNED = auto()
    GROUP_DECISION_ENDED = auto()
    OUTCOME_DECIDED = auto()
    # ここから下は時の経過か目覚めで 1 つずつ届き、ほかの種類と並ばないので、順は届く文に効かない
    MONSTER_APPEARED = auto()
    MONSTER_LEFT = auto()
    MONSTER_EMERGED = auto()
    MONSTER_VANISHED = auto()
    MONSTER_ATTACKED = auto()
    ITEM_RAN_OUT = auto()
    TIME_OF_DAY_CHANGED = auto()
    PERSON_WOKE_UP = auto()

    def is_perceived_even_with_others(self) -> bool:
        # 同じまとまりに並ぶ作者の文や打ちかかった文、ほかの人の着いた文は、このことを言うとは限らない
        return self in (
            StimulusKindInDeliveryOrder.PERSON_TELEPORTED_IN,
            StimulusKindInDeliveryOrder.MONSTER_FLED,
            StimulusKindInDeliveryOrder.MONSTER_DIED,
            StimulusKindInDeliveryOrder.PERSON_FELL,
            StimulusKindInDeliveryOrder.PERSON_DIED_ON_THE_SPOT,
            StimulusKindInDeliveryOrder.OWN_DEATH,
            StimulusKindInDeliveryOrder.STATUS_EFFECT_ENDED,
            StimulusKindInDeliveryOrder.STATUS_EFFECT_BEGAN,
        )
