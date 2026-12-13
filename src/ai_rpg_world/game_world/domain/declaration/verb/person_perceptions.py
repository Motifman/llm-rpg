from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final, final

from ai_rpg_world.game_world.domain.action.manner import Openly
from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import PerceptionDeclaration
from ai_rpg_world.game_world.domain.exception.perception_exception import PersonPerceptionNotFittingException
from ai_rpg_world.game_world.domain.perception import Noise, NoTarget, SightStimulus, Stimulus
from ai_rpg_world.game_world.domain.perception.people_present import WhoeverIsThere
from ai_rpg_world.game_world.domain.person.life_state import DiedOnTheSpot, HowPersonDied
from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts.location import NotAtSpot
from ai_rpg_world.game_world.domain.whereabouts.occupant import PersonBody

_NAMEABLE: Final = frozenset({"actor"})


def _require_fitting(row: str, perception: PerceptionDeclaration) -> None:
    perception.require_seen_by_someone(f"the {row} perception is told to whoever is beside the person")
    unfilled = sorted(perception.placeholders() - _NAMEABLE)
    if unfilled:
        raise PersonPerceptionNotFittingException(
            f"the {row} perception can name only {sorted(_NAMEABLE)}, but names {unfilled}"
        )
    if not isinstance(perception.target, NoTarget):
        raise PersonPerceptionNotFittingException(f"the {row} perception has no target")


def _always_delivered(stimuli: tuple[Stimulus, ...]) -> tuple[Stimulus, ...]:
    return tuple(
        replace(stimulus, always_delivered=True) if isinstance(stimulus, SightStimulus) else stimulus
        for stimulus in stimuli
    )


@final
@dataclass(frozen=True)
class PersonPerceptions:
    fell: PerceptionDeclaration
    died: PerceptionDeclaration
    died_on_the_spot: PerceptionDeclaration

    def __post_init__(self) -> None:
        _require_fitting("fell", self.fell)
        _require_fitting("died", self.died)
        _require_fitting("died_on_the_spot", self.died_on_the_spot)

    def fell_at(self, where: SpotId | NotAtSpot, person: PersonId, at: WorldTick) -> tuple[Stimulus, ...]:
        # 倒した行為と同じまとまりで届くので、作者の目撃の文と重なっても届ける。作者の文が倒れたことを言うとは限らない (#2547)
        return _always_delivered(self._seen_beside(self.fell, where, person, at))

    def died_at(
        self, where: SpotId | NotAtSpot, person: PersonId, at: WorldTick, how: HowPersonDied
    ) -> tuple[Stimulus, ...]:
        if isinstance(how, DiedOnTheSpot):
            # 殺した行為と同じまとまりで届くので、倒れた文と同じく作者の目撃の文と重なっても届ける (#2556)
            return _always_delivered(self._seen_beside(self.died_on_the_spot, where, person, at))
        return self._seen_beside(self.died, where, person, at)

    @staticmethod
    def _seen_beside(
        perception: PerceptionDeclaration, where: SpotId | NotAtSpot, person: PersonId, at: WorldTick
    ) -> tuple[Stimulus, ...]:
        if isinstance(where, NotAtSpot):
            return ()
        # 本人に、自分が倒れた・死んだことを見せない。気を失った間の文も、「自分は死んだ」も記憶へ流さないため (#2542、#2547)
        return perception.seen_at(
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
