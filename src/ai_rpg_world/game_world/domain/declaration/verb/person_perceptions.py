from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, final

from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import PerceptionDeclaration
from ai_rpg_world.game_world.domain.exception.perception_exception import PersonPerceptionNotFittingException
from ai_rpg_world.game_world.domain.perception import Noise, NoTarget, Stimulus
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.perception.where_it_happened import NotHeadingAnywhere, WhereItHappened
from ai_rpg_world.game_world.domain.person.life_state import DiedOnTheSpot, HowPersonDied
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts.location import NotAtSpot
from ai_rpg_world.game_world.domain.whereabouts.occupant import PersonBody

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns

_NAMEABLE: Final = {
    "fell": frozenset({"actor"}),
    "died": frozenset({"actor"}),
    "died_on_the_spot": frozenset({"actor"}),
    "fell_on_the_way": frozenset({"actor", "destination"}),
    "died_on_the_way": frozenset({"actor", "destination"}),
}


def _require_fitting(row: str, perception: PerceptionDeclaration) -> None:
    perception.require_seen_by_someone(f"the {row} perception is told to whoever is beside the person")
    unfilled = sorted(perception.placeholders() - _NAMEABLE[row])
    if unfilled:
        raise PersonPerceptionNotFittingException(
            f"the {row} perception can name only {sorted(_NAMEABLE[row])}, but names {unfilled}"
        )
    if not isinstance(perception.target, NoTarget):
        raise PersonPerceptionNotFittingException(f"the {row} perception has no target")


@final
@dataclass(frozen=True)
class PersonPerceptions:
    fell: PerceptionDeclaration
    died: PerceptionDeclaration
    died_on_the_spot: PerceptionDeclaration
    fell_on_the_way: PerceptionDeclaration
    died_on_the_way: PerceptionDeclaration

    def __post_init__(self) -> None:
        for row in _NAMEABLE:
            _require_fitting(row, getattr(self, row))

    def fell_at(
        self, happened: WhereItHappened, person: PersonId, at: WorldTick, nouns: DeclaredNouns
    ) -> tuple[Stimulus, ...]:
        return self._seen_beside(
            self.fell, self.fell_on_the_way, StimulusKindInDeliveryOrder.PERSON_FELL, happened, person, at, nouns
        )

    def died_at(
        self, happened: WhereItHappened, person: PersonId, at: WorldTick, how: HowPersonDied, nouns: DeclaredNouns
    ) -> tuple[Stimulus, ...]:
        if isinstance(how, DiedOnTheSpot):
            kind = StimulusKindInDeliveryOrder.PERSON_DIED_ON_THE_SPOT
            return self._seen_beside(self.died_on_the_spot, self.died_on_the_way, kind, happened, person, at, nouns)
        kind = StimulusKindInDeliveryOrder.PERSON_DIED_AFTER_FALLING
        return self._seen_beside(self.died, self.died, kind, happened, person, at, nouns)

    @staticmethod
    def _seen_beside(
        standing_there: PerceptionDeclaration,
        on_the_way: PerceptionDeclaration,
        kind: StimulusKindInDeliveryOrder,
        happened: WhereItHappened,
        person: PersonId,
        at: WorldTick,
        nouns: DeclaredNouns,
    ) -> tuple[Stimulus, ...]:
        where, heading = happened.spot(), happened.heading_for()
        if isinstance(where, NotAtSpot):
            return ()
        perception, names = (
            (standing_there, {})
            if isinstance(heading, NotHeadingAnywhere)
            else (on_the_way, {"destination": nouns.spot_of(heading).name})
        )
        # 本人に、自分が倒れた・死んだことを見せない。気を失った間の文も、「自分は死んだ」も記憶へ流さないため (#2542、#2547)
        return perception.seen_at(
            where,
            PersonBody(person),
            names,
            at,
            target=NoTarget(),
            source=Noise(),
            present=happened.present,
            kind=kind,
            withheld_from=frozenset({person}),
        )
