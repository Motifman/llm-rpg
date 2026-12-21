from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final, final

from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import PerceptionDeclaration
from ai_rpg_world.game_world.domain.exception.monster_declaration_exception import (
    MonsterPerceptionNotFittingException,
)
from ai_rpg_world.game_world.domain.lighting import Lighting, NoLightNoted
from ai_rpg_world.game_world.domain.perception import Noise, NoTarget, Stimulus
from ai_rpg_world.game_world.domain.perception.light_seen_by import LightBeforeItHappened, LightWhenTold
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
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
    "emerged": frozenset({"monster"}),
    "vanished": frozenset({"monster"}),
}
_TELLS_TARGET: Final = frozenset({"attacked"})


def _require_fitting(row: str, perception: PerceptionDeclaration) -> None:
    perception.require_seen_by_someone(f"the {row} perception is not an interaction with an object or item")
    unfilled = sorted(perception.placeholders() - _NAMEABLE[row])
    if unfilled:
        raise MonsterPerceptionNotFittingException(
            f"the {row} perception can name only {sorted(_NAMEABLE[row])}, but names {unfilled}"
        )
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
    emerged: PerceptionDeclaration
    vanished: PerceptionDeclaration

    def __post_init__(self) -> None:
        for row in _NAMEABLE:
            _require_fitting(row, getattr(self, row))

    def appeared_at(
        self, where: SpotId, origin: DisplayName, monster: MonsterId, called: DisplayName, at: WorldTick
    ) -> tuple[Stimulus, ...]:
        return self.appeared.seen_without_person_at(
            where, {"monster": called, "origin": origin}, at, monster, StimulusKindInDeliveryOrder.MONSTER_APPEARED
        )

    def left_from(
        self, where: SpotId, destination: DisplayName, monster: MonsterId, called: DisplayName, at: WorldTick
    ) -> tuple[Stimulus, ...]:
        return self.left.seen_without_person_at(
            where,
            {"monster": called, "destination": destination},
            at,
            monster,
            StimulusKindInDeliveryOrder.MONSTER_LEFT,
        )

    def emerged_at(self, where: SpotId, monster: MonsterId, called: DisplayName, at: WorldTick) -> tuple[Stimulus, ...]:
        return self.emerged.seen_without_person_at(
            where, {"monster": called}, at, monster, StimulusKindInDeliveryOrder.MONSTER_EMERGED
        )

    def vanished_from(
        self, where: SpotId, light: Lighting | NoLightNoted, monster: MonsterId, called: DisplayName, at: WorldTick
    ) -> tuple[Stimulus, ...]:
        return self.vanished.seen_without_person_at(
            where,
            {"monster": called},
            at,
            monster,
            StimulusKindInDeliveryOrder.MONSTER_VANISHED,
            light=LightWhenTold() if isinstance(light, NoLightNoted) else LightBeforeItHappened(light),
        )

    def attacked_at(
        self,
        happened: WhereItHappened,
        person: PersonId,
        monster: MonsterId,
        called: DisplayName,
        at: WorldTick,
    ) -> tuple[Stimulus, ...]:
        return self.attacked.seen_without_person_at(
            happened.spot_stood_on(),
            {"monster": called},
            at,
            monster,
            StimulusKindInDeliveryOrder.MONSTER_ATTACKED,
            target=person,
            present=happened.present,
        )

    def fled_at(
        self, happened: WhereItHappened, monster: MonsterId, called: DisplayName, at: WorldTick
    ) -> tuple[Stimulus, ...]:
        return self.fled.seen_without_person_at(
            happened.spot_stood_on(),
            {"monster": called},
            at,
            monster,
            StimulusKindInDeliveryOrder.MONSTER_FLED,
            present=happened.present,
        )

    def died_at(
        self, happened: WhereItHappened, killed_by: PersonId, called: DisplayName, at: WorldTick
    ) -> tuple[Stimulus, ...]:
        # 倒した人も、モンスターが倒れるのを見る。倒した手応えはこの文でしか伝わらない
        return self.died.seen_at(
            happened.spot_stood_on(),
            PersonBody(killed_by),
            {"monster": called},
            at,
            target=NoTarget(),
            source=Noise(),
            present=happened.present,
            kind=StimulusKindInDeliveryOrder.MONSTER_DIED,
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
    emerged: PerceptionDeclaration | KeptFromDefault = KeptFromDefault()
    vanished: PerceptionDeclaration | KeptFromDefault = KeptFromDefault()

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
