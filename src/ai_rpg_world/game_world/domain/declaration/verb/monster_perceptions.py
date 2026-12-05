from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final, final

from ai_rpg_world.game_world.domain.action.manner import Openly
from ai_rpg_world.game_world.domain.declaration.no_announcement import NoAnnouncement
from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import PerceptionDeclaration
from ai_rpg_world.game_world.domain.exception.monster_declaration_exception import (
    MonsterPerceptionNotFittingException,
)
from ai_rpg_world.game_world.domain.perception import Noise, NoTarget, SightStimulus, Stimulus
from ai_rpg_world.game_world.domain.perception.people_present import WhoeverIsThere
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    MonsterId,
    MonsterSpecId,
    PersonId,
    SpotId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts.occupant import PersonBody

_NAMEABLE: Final = {
    "appeared": frozenset({"monster", "origin"}),
    "left": frozenset({"monster", "destination"}),
    "attacked": frozenset({"monster", "target"}),
    "fled": frozenset({"monster"}),
    "died": frozenset({"actor", "monster"}),
}
_TELLS_TARGET: Final = frozenset({"attacked"})


def _require_fitting(row: str, perception: PerceptionDeclaration) -> None:
    unfilled = sorted(perception.placeholders() - _NAMEABLE[row])
    if unfilled:
        raise MonsterPerceptionNotFittingException(
            f"the {row} perception can name only {sorted(_NAMEABLE[row])}, but names {unfilled}"
        )
    if not isinstance(perception.announcement, NoAnnouncement):
        raise MonsterPerceptionNotFittingException(f"the {row} perception announces to no one")
    if row in _TELLS_TARGET and isinstance(perception.target, NoTarget):
        raise MonsterPerceptionNotFittingException(f"the {row} perception must tell the attacked person")
    if row not in _TELLS_TARGET and not isinstance(perception.target, NoTarget):
        raise MonsterPerceptionNotFittingException(f"the {row} perception has no target")


@final
@dataclass(frozen=True)
class MonsterPerceptions:
    appeared: PerceptionDeclaration
    left: PerceptionDeclaration
    attacked: PerceptionDeclaration
    fled: PerceptionDeclaration
    died: PerceptionDeclaration

    def __post_init__(self) -> None:
        for row in _NAMEABLE:
            _require_fitting(row, getattr(self, row))

    def appeared_at(
        self, where: SpotId, origin: DisplayName, monster: MonsterId, called: DisplayName, at: WorldTick
    ) -> tuple[Stimulus, ...]:
        return self.appeared.seen_without_person_at(where, {"monster": called, "origin": origin}, at, monster)

    def left_from(
        self, where: SpotId, destination: DisplayName, monster: MonsterId, called: DisplayName, at: WorldTick
    ) -> tuple[Stimulus, ...]:
        return self.left.seen_without_person_at(where, {"monster": called, "destination": destination}, at, monster)

    def attacked_at(
        self, where: SpotId, person: PersonId, monster: MonsterId, called: DisplayName, at: WorldTick
    ) -> tuple[Stimulus, ...]:
        # 襲われた人は、ほかの文と重なっても襲われたことを知る。HP が減ったことはこの文でしか伝わらない
        return _delivered_even_with_others(
            self.attacked.seen_without_person_at(where, {"monster": called}, at, monster, target=person)
        )

    def fled_at(self, where: SpotId, monster: MonsterId, called: DisplayName, at: WorldTick) -> tuple[Stimulus, ...]:
        # 打たれて逃げると決めたときは、打ちかかった文と同じまとまりで届く。重ねて届けないと、逃げたことが伝わらない
        return _delivered_even_with_others(self.fled.seen_without_person_at(where, {"monster": called}, at, monster))

    def died_at(self, where: SpotId, killed_by: PersonId, called: DisplayName, at: WorldTick) -> tuple[Stimulus, ...]:
        # とどめの一撃と同じまとまりで届くので、打ちかかった文と重なっても届ける (D2268-20 の、重ねて届けるものの扱い)。
        # 倒した人も、獣が倒れるのを見る。倒した手応えはこの文でしか伝わらない
        stimuli = self.died.seen_at(
            where,
            PersonBody(killed_by),
            {"monster": called},
            at,
            target=NoTarget(),
            manner=Openly(),
            source=Noise(),
            present=WhoeverIsThere(),
        )
        return _delivered_even_with_others(stimuli)


def _delivered_even_with_others(stimuli: tuple[Stimulus, ...]) -> tuple[Stimulus, ...]:
    return tuple(
        replace(stimulus, always_delivered=True) if isinstance(stimulus, SightStimulus) else stimulus
        for stimulus in stimuli
    )


@final
@dataclass(frozen=True)
class KeptFromDefault:
    pass


@final
@dataclass(frozen=True)
class MonsterPerceptionsDeclaration:
    spec: MonsterSpecId
    appeared: PerceptionDeclaration | KeptFromDefault = KeptFromDefault()
    left: PerceptionDeclaration | KeptFromDefault = KeptFromDefault()
    attacked: PerceptionDeclaration | KeptFromDefault = KeptFromDefault()
    fled: PerceptionDeclaration | KeptFromDefault = KeptFromDefault()
    died: PerceptionDeclaration | KeptFromDefault = KeptFromDefault()

    def __post_init__(self) -> None:
        for row in _NAMEABLE:
            written = getattr(self, row)
            if isinstance(written, PerceptionDeclaration):
                _require_fitting(row, written)

    def over(self, default: MonsterPerceptions) -> MonsterPerceptions:
        # 書かなかった行は世界の既定のまま。種類ごとに全部の行を書かせると、行が増えるたびに書き直しになる
        written = {row: getattr(self, row) for row in _NAMEABLE}
        return replace(
            default,
            **{row: perception for row, perception in written.items() if isinstance(perception, PerceptionDeclaration)},
        )
