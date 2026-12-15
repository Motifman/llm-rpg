from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.action.manner import Openly
from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import (
    NoFailureWitness,
    PerceptionDeclaration,
)
from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    PartNotFittingSeenArrivingException,
    UnfilledNameInSeenArrivingException,
)
from ai_rpg_world.game_world.domain.people import NameInText
from ai_rpg_world.game_world.domain.perception import Noise, NoTarget, Stimulus
from ai_rpg_world.game_world.domain.perception.people_present import WhoeverIsThere
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.value_object import SpotId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonOccupant

_NAMEABLE = frozenset({"actor", "destination"})


@final
@dataclass(frozen=True)
class SeenArriving:
    perception: PerceptionDeclaration

    def __post_init__(self) -> None:
        unfilled = sorted(self.perception.placeholders() - _NAMEABLE)
        if unfilled:
            raise UnfilledNameInSeenArrivingException(
                f"how a teleport is seen arriving can name only {sorted(_NAMEABLE)}, but names {unfilled}"
            )
        if not isinstance(self.perception.target, NoTarget):
            raise PartNotFittingSeenArrivingException("a teleport has no target to tell")
        if not isinstance(self.perception.on_failure, NoFailureWitness):
            raise PartNotFittingSeenArrivingException("a teleport does not fail, so nothing is seen on failure")
        self.perception.require_seen_by_someone("leave seen_arriving unwritten when the arrival is not seen")

    def seen_at(
        self, where: SpotId, arriving: PersonOccupant, destination: NameInText, at: WorldTick
    ) -> tuple[Stimulus, ...]:
        # 同じまとまりに並ぶほかの人の着いたところに押し出されると、来たことが伝わらないので、この種類は重ねて見せる。
        # 音は何人来たかを伝えないので重ねない
        return self.perception.seen_at(
            where,
            arriving,
            {"destination": destination},
            at,
            target=NoTarget(),
            manner=Openly(),
            source=Noise(),
            present=WhoeverIsThere(),
            kind=StimulusKindInDeliveryOrder.PERSON_TELEPORTED_IN,
            # 着いた本人には、自分の着いたところの目撃は届けない
            withheld_from=frozenset({arriving.person}),
        )
