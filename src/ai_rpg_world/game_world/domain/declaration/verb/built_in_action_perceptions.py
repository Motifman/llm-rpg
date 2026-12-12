from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, final

from typing_extensions import assert_never

from ai_rpg_world.game_world.domain.action.manner import Openly
from ai_rpg_world.game_world.domain.action.speech import OrdinaryVoice, Shout, SpeechReach, Whisper
from ai_rpg_world.game_world.domain.declaration.no_announcement import NoAnnouncement
from ai_rpg_world.game_world.domain.declaration.verb.built_in_perception_row import BuiltInPerceptionRow
from ai_rpg_world.game_world.domain.declaration.verb.item_name_joiner import ItemNameJoiner
from ai_rpg_world.game_world.domain.declaration.verb.noticed_on_waking import NoticedOnWaking
from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import PerceptionDeclaration
from ai_rpg_world.game_world.domain.design_flaw import DesignFlaw, DesignLocation
from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    AnnouncementInBuiltInActionPerceptionException,
    NotBuiltInActionPerceptionException,
    PerceptionOfKindNotDeclaredException,
    TargetTextNotFittingTargetException,
    TargetTextWithoutTargetException,
    UnfilledNameInBuiltInActionPerceptionException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception import Noise, NoTarget, Stimulus
from ai_rpg_world.game_world.domain.perception.people_present import WhoeverIsThere
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.rules.world_rules import WorldRules
from ai_rpg_world.game_world.domain.value_object import SpotId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import CameThrough, PersonOccupant, Teleported

_NAMEABLE_TO_ARRIVER = frozenset({"actor", "destination"})

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns


@final
@dataclass(frozen=True)
class BuiltInActionPerceptions:
    by_kind: Mapping[ActionKind, PerceptionDeclaration]
    whisper: PerceptionDeclaration
    ordinary_voice: PerceptionDeclaration
    shout: PerceptionDeclaration
    ordinary_voice_toward: PerceptionDeclaration
    shout_toward: PerceptionDeclaration
    arrival: PerceptionDeclaration
    introduction_with_words: PerceptionDeclaration
    arrival_known_to_arriver: TextWithUnassignedPeople
    item_joiner: ItemNameJoiner

    def __post_init__(self) -> None:
        not_built_in = sorted(kind.name for kind in self.by_kind.keys() - BuiltInPerceptionRow.kinds())
        if not_built_in:
            raise NotBuiltInActionPerceptionException(
                f"BuiltInActionPerceptions.by_kind must not declare {not_built_in}, which are not perceived through it"
            )
        for row, perception in self.rows():
            perception.require_seen_by_someone(
                f"the {row.name} perception is not an interaction with an object or item"
            )
            # 知らせの相手は行為の前の世界で選ぶもので、組み込みの行為には選ぶ人がいない。書いても届かない。
            if not isinstance(perception.announcement, NoAnnouncement):
                raise AnnouncementInBuiltInActionPerceptionException(
                    f"the {row.name} perception cannot announce to people chosen elsewhere"
                )
            unfilled = sorted(perception.placeholders() - row.nameable)
            if unfilled:
                raise UnfilledNameInBuiltInActionPerceptionException(
                    f"the {row.name} perception can name only {sorted(row.nameable)}, but names {unfilled}"
                )
            if isinstance(perception.target, NoTarget):
                continue
            if not row.has_target:
                raise TargetTextWithoutTargetException(
                    f"the {row.name} perception has no target to tell, but writes a target text"
                )
            if row.target_is_down != isinstance(perception.target, NoticedOnWaking):
                raise TargetTextNotFittingTargetException(
                    f"the {row.name} perception tells its target only "
                    + ("what is noticed on waking" if row.target_is_down else "what is seen")
                )
        unfilled = sorted(self.arrival_known_to_arriver.placeholders() - _NAMEABLE_TO_ARRIVER)
        if unfilled:
            raise UnfilledNameInBuiltInActionPerceptionException(
                f"what the arriver knows can name only {sorted(_NAMEABLE_TO_ARRIVER)}, but names {unfilled}"
            )
        object.__setattr__(self, "by_kind", MappingProxyType(dict(self.by_kind)))

    def rows(self) -> tuple[tuple[BuiltInPerceptionRow, PerceptionDeclaration], ...]:
        return (
            *((BuiltInPerceptionRow.of_kind(kind), perception) for kind, perception in self.by_kind.items()),
            (BuiltInPerceptionRow.whisper(), self.whisper),
            (BuiltInPerceptionRow.speak(), self.ordinary_voice),
            (BuiltInPerceptionRow.shout(), self.shout),
            (BuiltInPerceptionRow.speak_to(), self.ordinary_voice_toward),
            (BuiltInPerceptionRow.shout_to(), self.shout_toward),
            (BuiltInPerceptionRow.arrival(), self.arrival),
            (BuiltInPerceptionRow.introduction_with_words(), self.introduction_with_words),
        )

    def speech(self, reach: SpeechReach) -> PerceptionDeclaration:
        if isinstance(reach, Whisper):
            return self.whisper
        if isinstance(reach, OrdinaryVoice):
            return self.ordinary_voice_toward if reach.calls_someone() else self.ordinary_voice
        if isinstance(reach, Shout):
            return self.shout_toward if reach.calls_someone() else self.shout
        assert_never(reach)

    def arrival_seen_at(
        self,
        where: SpotId,
        arriving: PersonOccupant,
        origin: CameThrough | Teleported,
        nouns: DeclaredNouns,
        at: WorldTick,
    ) -> tuple[Stimulus, ...]:
        if isinstance(origin, Teleported):
            return origin.seen_arriving.seen_at(where, arriving, nouns.spot_of(where).name, at)
        return self.arrival.seen_at(
            where,
            arriving,
            {
                "origin": nouns.spot_of(origin.spot).name,
                "passage": nouns.passage_of(origin.passage).name,
                "destination": nouns.spot_of(where).name,
            },
            at,
            target=NoTarget(),
            manner=Openly(),
            source=Noise(),
            present=WhoeverIsThere(),
            # 着いた本人には、目撃の文ではなく、着いたことを本人の知覚として返す
            withheld_from=frozenset({arriving.person}),
        )

    def of_kind(self, kind: ActionKind) -> PerceptionDeclaration:
        if kind not in self.by_kind:
            raise PerceptionOfKindNotDeclaredException(f"no perception of {kind.name} is declared")
        return self.by_kind[kind]

    def flaws_for(self, rules: WorldRules, at: DesignLocation) -> list[DesignFlaw]:
        performable = BuiltInPerceptionRow.kinds()
        if not rules.allows_tending():
            performable -= {ActionKind.TEND}
        missing = sorted(kind.name for kind in performable - self.by_kind.keys())
        if missing:
            return [DesignFlaw(at, f"lacks how {missing} are perceived")]
        return []
