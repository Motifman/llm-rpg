from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, TypeVar, final

from typing_extensions import Self

from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
from ai_rpg_world.game_world.domain.action.action_arguments import TextArgumentValue
from ai_rpg_world.game_world.domain.action.common_rule_refusal import (
    NoOneFoundInTheDark,
    NotAllowedInThisStage,
    NotCarrying,
    NotTogether,
    OutOfReach,
)
from ai_rpg_world.game_world.domain.condition.subject import SubjectKind
from ai_rpg_world.game_world.domain.declaration.progress import WorldStageDeclaration
from ai_rpg_world.game_world.domain.declaration.progress.no_world_stages import NoWorldStages
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.person import FallCause
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.value_object import (
    Count,
    InteractionId,
    ItemSpecId,
    MonsterId,
    ObjectId,
    PersonId,
    SpotId,
)
from ai_rpg_world.game_world.domain.value_object.argument_name import ArgumentName
from ai_rpg_world.game_world.domain.whereabouts import AtSpot, MonsterBody, PersonBody, PersonOccupant

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.action_entrances import ActionEntrances
    from ai_rpg_world.game_world.domain.action.action_fixed_before_effect import ActionFixedBeforeEffect
    from ai_rpg_world.game_world.domain.action.action_outcome_for_actor import NothingNoticed
    from ai_rpg_world.game_world.domain.action.actor_situation import ActorSituation
    from ai_rpg_world.game_world.domain.action.choice_wording import ChoiceWording
    from ai_rpg_world.game_world.domain.action.offered_action import OfferedAction
    from ai_rpg_world.game_world.domain.action.unfound_listener import UnfoundListener
    from ai_rpg_world.game_world.domain.action.witnessed_act import WitnessedAct
    from ai_rpg_world.game_world.domain.condition.aggregate_readings import PersonVitalsReading
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
    from ai_rpg_world.game_world.domain.people import TextAboutPeople
    from ai_rpg_world.game_world.domain.person import PersonVitals
    from ai_rpg_world.game_world.domain.rules.fatigue_rule import FatigueRule


@final
@dataclass(frozen=True)
class LivingOnly:
    def admits_departed(self) -> bool:
        return False


@final
@dataclass(frozen=True)
class LivingOrDeparted:
    def admits_departed(self) -> bool:
        return True


ActorRequirement = LivingOnly | LivingOrDeparted


@final
@dataclass(frozen=True)
class WithPerson:
    person: PersonId

    def refusal_for(self, actor: PersonOccupant, facts: WorldFacts) -> NotTogether | None:
        if facts.whereabouts().are_together(actor, PersonBody(self.person)):
            return None
        return NotTogether()


@final
@dataclass(frozen=True)
class WithObject:
    obj: ObjectId

    def refusal_for(self, actor: PersonOccupant, facts: WorldFacts) -> NotTogether | OutOfReach | None:
        nouns = facts.nouns()
        obj = nouns.object_of(self.obj)
        whereabouts = facts.whereabouts()
        at_spot_of_object = whereabouts.can_reach(actor, obj, ())
        if not at_spot_of_object:
            return NotTogether()
        if not whereabouts.can_reach(actor, obj, nouns.sections_at(obj.spot_id)):
            return OutOfReach()
        return None


@final
@dataclass(frozen=True)
class WithGroundItem:
    item: ItemInstanceId

    def refusal_for(self, actor: PersonOccupant, facts: WorldFacts) -> NotTogether | None:
        location = facts.whereabouts().location_of(actor)
        if isinstance(location, AtSpot) and facts.ground_items(location.spot).contains(self.item):
            return None
        return NotTogether()


@final
@dataclass(frozen=True)
class WithCarriedItem:
    item: ItemInstanceId

    def refusal_for(self, actor: PersonOccupant, facts: WorldFacts) -> NotCarrying | None:
        if self.item in facts.inventory(actor.person).items():
            return None
        return NotCarrying()


@final
@dataclass(frozen=True)
class WithMonster:
    monster: MonsterId

    def refusal_for(self, actor: PersonOccupant, facts: WorldFacts) -> NotTogether | None:
        if facts.whereabouts().are_together(actor, MonsterBody(self.monster)):
            return None
        return NotTogether()


CopresenceRequirement = WithPerson | WithObject | WithGroundItem | WithCarriedItem | WithMonster


@final
@dataclass(frozen=True)
class UsesBody:
    def is_too_tiring_for(self, vitals: PersonVitalsReading, rule: FatigueRule) -> bool:
        return vitals.fatigue_reached_limit(rule)

    def tire(self, vitals: PersonVitals, rule: FatigueRule) -> None:
        vitals.exert(rule)

    def lets_body_rest(self) -> bool:
        return False


@final
@dataclass(frozen=True)
class DoesNotUseBody:
    def is_too_tiring_for(self, vitals: PersonVitalsReading, rule: FatigueRule) -> bool:
        return False

    def tire(self, vitals: PersonVitals, rule: FatigueRule) -> None:
        pass

    def lets_body_rest(self) -> bool:
        return True


Exertion = UsesBody | DoesNotUseBody


_Reply = TypeVar("_Reply")


class ActionAttempt(Protocol):
    @property
    def actor(self) -> PersonId: ...

    def kind(self) -> ActionKind: ...

    def actor_requirement(self) -> ActorRequirement: ...

    def copresence_requirements(self) -> tuple[CopresenceRequirement, ...]: ...

    def exertion(self) -> Exertion: ...

    def person_as(self, kind: SubjectKind) -> PersonId: ...

    def this_item(self) -> ItemInstanceId: ...

    def items_handled(self) -> tuple[ItemInstanceId, ...]: ...

    def acting_person(self) -> PersonId | NoActingPerson: ...

    def argument(self, name: ArgumentName) -> TextArgumentValue | ItemInstanceId: ...

    def fall_cause_for(self, victim: PersonId) -> FallCause: ...

    def search_count_of(self, person: PersonId, spot: SpotId, facts: WorldFacts) -> Count: ...

    def took_part_in_joint_action(self, person: PersonId) -> bool: ...

    def can_start_while_busy(self) -> bool: ...

    def is_waiting(self) -> bool: ...

    def refusal_in(self, stage: WorldStageDeclaration | NoWorldStages) -> NotAllowedInThisStage | None: ...

    def done_as(self) -> frozenset[ActionKind | InteractionId]: ...

    def operates(self, obj: ObjectId, interaction: InteractionId) -> bool: ...

    def hidden_while_unmet(self) -> bool: ...

    def witnessed_in(self, design: WorldDesign, situation: ActorSituation) -> WitnessedAct: ...

    def noticed_in(
        self, design: WorldDesign, situation: ActorSituation, facts: WorldFacts
    ) -> TextAboutPeople | NothingNoticed: ...

    def summary_in(self, design: WorldDesign, situation: ActorSituation) -> TextAboutPeople: ...

    def ongoing_in(self, design: WorldDesign, situation: ActorSituation) -> TextAboutPeople: ...

    def refused_summary_in(self, design: WorldDesign, situation: ActorSituation) -> TextAboutPeople: ...

    def fixed_before_effect(self, design: WorldDesign, facts: WorldFacts) -> ActionFixedBeforeEffect: ...

    def aimed_in(self, facts: WorldFacts) -> Self | NoOneFoundInTheDark: ...

    def settled_in(self, design: WorldDesign, facts: WorldFacts) -> Self: ...

    def offered_as(self, wording: ChoiceWording) -> OfferedAction: ...

    def chosen_with(self, values: Mapping[str, TextArgumentValue | ItemInstanceId]) -> Self: ...

    def toward_unfound_listener(self, listener: UnfoundListener) -> Self: ...

    def entered_through(self, entrances: ActionEntrances[_Reply]) -> _Reply: ...
