from __future__ import annotations

from dataclasses import dataclass, replace
from typing import final

from ai_rpg_world.game_world.domain.action.manner import Openly
from ai_rpg_world.game_world.domain.declaration.no_announcement import NoAnnouncement
from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import PerceptionDeclaration
from ai_rpg_world.game_world.domain.exception.monster_declaration_exception import (
    MonsterPerceptionNotFittingException,
)
from ai_rpg_world.game_world.domain.perception import Noise, NoTarget, SightStimulus, Stimulus
from ai_rpg_world.game_world.domain.perception.people_present import WhoeverIsThere
from ai_rpg_world.game_world.domain.value_object import DisplayName, MonsterSpecId, PersonId, SpotId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts.occupant import PersonBody

_NAMEABLE_WHEN_DIED = frozenset({"actor", "monster"})


@final
@dataclass(frozen=True)
class MonsterPerceptions:
    died: PerceptionDeclaration

    def __post_init__(self) -> None:
        unfilled = sorted(self.died.placeholders() - _NAMEABLE_WHEN_DIED)
        if unfilled:
            raise MonsterPerceptionNotFittingException(
                f"the died perception can name only {sorted(_NAMEABLE_WHEN_DIED)}, but names {unfilled}"
            )
        if not isinstance(self.died.target, NoTarget) or not isinstance(self.died.announcement, NoAnnouncement):
            raise MonsterPerceptionNotFittingException("the died perception has no target and announces to no one")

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
        return tuple(
            replace(stimulus, always_delivered=True) if isinstance(stimulus, SightStimulus) else stimulus
            for stimulus in stimuli
        )


@final
@dataclass(frozen=True)
class MonsterPerceptionsDeclaration:
    spec: MonsterSpecId
    perceptions: MonsterPerceptions
