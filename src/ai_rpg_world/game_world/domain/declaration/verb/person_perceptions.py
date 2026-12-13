from __future__ import annotations

from dataclasses import dataclass
from typing import Final, final

from ai_rpg_world.game_world.domain.action.manner import Openly
from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import PerceptionDeclaration
from ai_rpg_world.game_world.domain.exception.perception_exception import PersonPerceptionNotFittingException
from ai_rpg_world.game_world.domain.perception import Noise, NoTarget, Stimulus
from ai_rpg_world.game_world.domain.perception.people_present import WhoeverIsThere
from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts.location import NotAtSpot
from ai_rpg_world.game_world.domain.whereabouts.occupant import PersonBody

_NAMEABLE_WHEN_DIED: Final = frozenset({"actor"})


@final
@dataclass(frozen=True)
class PersonPerceptions:
    died: PerceptionDeclaration

    def __post_init__(self) -> None:
        self.died.require_seen_by_someone("the died perception is told to whoever is beside the dead")
        unfilled = sorted(self.died.placeholders() - _NAMEABLE_WHEN_DIED)
        if unfilled:
            raise PersonPerceptionNotFittingException(
                f"the died perception can name only {sorted(_NAMEABLE_WHEN_DIED)}, but names {unfilled}"
            )
        if not isinstance(self.died.target, NoTarget):
            raise PersonPerceptionNotFittingException("the died perception has no target")

    def died_at(self, where: SpotId | NotAtSpot, person: PersonId, at: WorldTick) -> tuple[Stimulus, ...]:
        if isinstance(where, NotAtSpot):
            return ()
        # 去った人として同じ場所に置かれる本人に、自分の死を見せない。「自分は死んだ」を記憶へ流さないため (#2542)
        return self.died.seen_at(
            where,
            PersonBody(person),
            {},
            at,
            target=NoTarget(),
            manner=Openly(),
            source=Noise(),
            present=WhoeverIsThere(),
            withheld_from=frozenset({person}),
        )
