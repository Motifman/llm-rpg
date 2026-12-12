from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.action.manner import Openly
from ai_rpg_world.game_world.domain.declaration.no_announcement import NoAnnouncement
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
        # 知らせの相手は行為の前の世界で選ぶもので、着いた先で見えることとは別に書く
        if not isinstance(self.perception.announcement, NoAnnouncement):
            raise PartNotFittingSeenArrivingException("how a teleport is seen arriving cannot announce")
        if not isinstance(self.perception.on_failure, NoFailureWitness):
            raise PartNotFittingSeenArrivingException("a teleport does not fail, so nothing is seen on failure")

    def seen_at(
        self, where: SpotId, arriving: PersonOccupant, destination: NameInText, at: WorldTick
    ) -> tuple[Stimulus, ...]:
        return self.perception.seen_at(
            where,
            arriving,
            {"destination": destination},
            at,
            target=NoTarget(),
            manner=Openly(),
            source=Noise(),
            present=WhoeverIsThere(),
            # 着いた本人には目撃の文を届けない。着いたことは、瞬間移動させた操作の成功の文や知らせが伝える
            withheld_from=frozenset({arriving.person}),
        )
