from __future__ import annotations

import heapq
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import partial
from typing import TYPE_CHECKING, final

from ai_rpg_world.being.contract import Orientation
from ai_rpg_world.game_world.domain.action.trigger import WorldTimePassing
from ai_rpg_world.game_world.domain.condition.condition import Condition, NoText
from ai_rpg_world.game_world.domain.condition.connectives import AllOfCondition
from ai_rpg_world.game_world.domain.declaration.belongings_texts import BelongingsTexts
from ai_rpg_world.game_world.domain.declaration.briefing_headings import BriefingHeadings
from ai_rpg_world.game_world.domain.declaration.choice_descriptions import ChoiceDescriptions
from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
from ai_rpg_world.game_world.domain.declaration.group_decision_texts import GroupDecisionTexts
from ai_rpg_world.game_world.domain.declaration.initial_world import InitialWorld
from ai_rpg_world.game_world.domain.declaration.monster import (
    MonsterDoingTexts,
    MonsterHealthTexts,
)
from ai_rpg_world.game_world.domain.declaration.name_learning_texts import NameLearningTexts
from ai_rpg_world.game_world.domain.declaration.progress import WorldStageDeclaration
from ai_rpg_world.game_world.domain.declaration.progress.no_world_stages import NoWorldStages
from ai_rpg_world.game_world.domain.declaration.refusal_texts import RefusalTexts
from ai_rpg_world.game_world.domain.declaration.rule_placement import RulePlacement
from ai_rpg_world.game_world.domain.declaration.search_texts import SearchTexts
from ai_rpg_world.game_world.domain.declaration.surroundings_texts import SurroundingsTexts
from ai_rpg_world.game_world.domain.declaration.time_and_weather import (
    ClockWording,
    DayNightDeclaration,
    NoDayNight,
    NoWeather,
    WeatherDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.verb import (
    BuiltInActionPerceptions,
    DiscoverableDeclaration,
    DistantViewsDeclaration,
    GroupDecisionRulesDeclaration,
    HappeningDeclaration,
    InteractionDeclaration,
    ItemInteractionDeclaration,
    ItemUseDeclaration,
    JointActionDeclaration,
    ObjectInteractionDeclaration,
    ObjectLooksDeclaration,
    PassageTraversalDeclaration,
    ReactionDeclaration,
    SectionAccessDeclaration,
    WorldEndingDeclaration,
    WorldStageEffectsDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.verb.action_texts import ActionTextKey, ActionTexts
from ai_rpg_world.game_world.domain.declaration.verb.monster_perceptions import (
    MonsterPerceptions,
    MonsterPerceptionsDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.verb.monster_presence_declaration import (
    AlwaysPresent,
    MonsterPresenceDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.verb.person_perceptions import PersonPerceptions
from ai_rpg_world.game_world.domain.declaration.working_memory_texts import WorkingMemoryTexts
from ai_rpg_world.game_world.domain.declaration.world_design_review import (
    DeclaredWorldTime,
    WorldDesignReview,
    design_location,
    duplicate_flaws,
    labels_alike_flaws,
    one_per_noun_flaws,
)
from ai_rpg_world.game_world.domain.declaration.world_introduction import WorldIntroduction
from ai_rpg_world.game_world.domain.declaration.world_map import WorldMap, WorldMapWording
from ai_rpg_world.game_world.domain.declaration.world_progress_effects import WorldProgressEffects
from ai_rpg_world.game_world.domain.declaration.world_words import WorldWords
from ai_rpg_world.game_world.domain.design_flaw import DesignFlaw, DesignLocation, DesignWarning
from ai_rpg_world.game_world.domain.effect.combined_effects import NoEffect
from ai_rpg_world.game_world.domain.exception.objects_and_items_exception import ItemNotUsableException
from ai_rpg_world.game_world.domain.exception.world_design_exception import (
    UndeclaredVerbException,
    WorldDesignFlawsException,
)
from ai_rpg_world.game_world.domain.perception.own_action_completion import OwnActionCompletion
from ai_rpg_world.game_world.domain.person.status_effect import StatusEffect
from ai_rpg_world.game_world.domain.rules.world_rules import WorldRules
from ai_rpg_world.game_world.domain.value_object import (
    GroupDecisionId,
    InteractionId,
    ItemSpecId,
    MonsterSpawnId,
    MonsterSpecId,
    ObjectId,
    PassageId,
    SpotId,
    SpotSectionId,
    WorldStageId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.value_object.argument_name import ArgumentName
from ai_rpg_world.game_world.domain.value_object.happening_id import HappeningId
from ai_rpg_world.game_world.domain.value_object.joint_action_id import JointActionId
from ai_rpg_world.game_world.domain.whereabouts.location import NotAtSpot
from ai_rpg_world.game_world.domain.whereabouts.occupant import MonsterBody, PersonBody
from ai_rpg_world.game_world.domain.whereabouts.route import NoRoute, Route
from ai_rpg_world.game_world.domain.whereabouts.whereabouts_events import CameThrough, Teleported

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates
    from ai_rpg_world.game_world.domain.monster.monster import (
        MonsterAttackedPersonEvent,
        MonsterDiedEvent,
        MonsterLeftWorldEvent,
        MonsterSpawnedEvent,
        MonsterStateChangedEvent,
    )
    from ai_rpg_world.game_world.domain.monster.monster_state import MonsterWays
    from ai_rpg_world.game_world.domain.perception.stimulus import Stimulus
    from ai_rpg_world.game_world.domain.person.person_vitals_events import (
        PersonDiedEvent,
        PersonFellEvent,
        StatusEffectAddedEvent,
        StatusEffectExpiredEvent,
    )
    from ai_rpg_world.game_world.domain.whereabouts import Occupant
    from ai_rpg_world.game_world.domain.world_progress.group_decision import (
        BallotCastEvent,
        ChoiceWithdrawnEvent,
        GroupDecisionReachedEvent,
        GroupDecisionStartedEvent,
        GroupDecisionUnresolvedEvent,
    )

_WORLD_LOCATION = DesignLocation("world", "world", "")
_ALWAYS = AllOfCondition(children=(), failure_text=NoText())


@final
@dataclass(frozen=True)
class NotUsable:
    def apply(self, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        raise ItemNotUsableException("the item has no declared use")


def _declared_arguments(interaction: InteractionDeclaration) -> frozenset[ArgumentName]:
    return frozenset(argument.name for argument in interaction.arguments)


class WorldDesign:
    def __init__(
        self,
        nouns: DeclaredNouns,
        object_interactions: tuple[ObjectInteractionDeclaration, ...],
        item_interactions: tuple[ItemInteractionDeclaration, ...],
        item_uses: tuple[ItemUseDeclaration, ...],
        section_accesses: tuple[SectionAccessDeclaration, ...],
        passage_traversals: tuple[PassageTraversalDeclaration, ...],
        world_stage_effects: tuple[WorldStageEffectsDeclaration, ...],
        object_looks: tuple[ObjectLooksDeclaration, ...],
        group_decision_rules: tuple[GroupDecisionRulesDeclaration, ...],
        happenings: tuple[HappeningDeclaration, ...],
        reactions: tuple[ReactionDeclaration, ...],
        discoverables: tuple[DiscoverableDeclaration, ...],
        joint_actions: tuple[JointActionDeclaration, ...],
        person_interactions: tuple[InteractionDeclaration, ...],
        ending: WorldEndingDeclaration,
        world_rules: WorldRules,
        refusal_texts: RefusalTexts,
        built_in_action_perceptions: BuiltInActionPerceptions,
        action_texts: ActionTexts,
        surroundings_texts: SurroundingsTexts,
        clock_wording: ClockWording,
        belongings_texts: BelongingsTexts,
        group_decision_texts: GroupDecisionTexts,
        search_texts: SearchTexts,
        name_learning_texts: NameLearningTexts,
        world_map_wording: WorldMapWording,
        choice_descriptions: ChoiceDescriptions,
        working_memory_texts: WorkingMemoryTexts,
        world_words: WorldWords,
        weather: WeatherDeclaration | NoWeather,
        day_night: DayNightDeclaration | NoDayNight,
        initial_stage: WorldStageDeclaration | NoWorldStages,
        introduction: WorldIntroduction,
        briefing_headings: BriefingHeadings,
        monster_health: MonsterHealthTexts,
        monster_doing: MonsterDoingTexts,
        monster_perceptions: MonsterPerceptions,
        monster_perceptions_by_spec: tuple[MonsterPerceptionsDeclaration, ...],
        person_perceptions: PersonPerceptions,
        monster_presences: tuple[MonsterPresenceDeclaration, ...],
        warnings: tuple[DesignWarning, ...],
        distant_views: tuple[DistantViewsDeclaration, ...],
    ) -> None:
        self._nouns = nouns
        self._object_interactions = {
            (declared.obj.object_id, declared.interaction.interaction_id): declared.interaction
            for declared in object_interactions
        }
        self._item_interactions = {
            (declared.item_spec.item_spec_id, declared.interaction.interaction_id): declared.interaction
            for declared in item_interactions
        }
        self._item_uses = {declared.item_spec.item_spec_id: declared for declared in item_uses}
        self._section_accesses = {declared.section.section_id: declared for declared in section_accesses}
        self._passage_traversals = {declared.passage.passage_id: declared.condition for declared in passage_traversals}
        self._passages_closed_to_monsters = frozenset(
            declared.passage.passage_id for declared in passage_traversals if declared.keeps_monsters_out()
        )
        self._world_stage_effects = {declared.stage.stage_id: declared for declared in world_stage_effects}
        self._object_looks = {declared.object_id: declared for declared in object_looks}
        self._distant_views = {declared.spot_id: declared for declared in distant_views}
        self._group_decision_rules = {declared.decision.decision_id: declared for declared in group_decision_rules}
        self._world_progress_effects = WorldProgressEffects(self._group_decision_rules, self.world_stage_effects)
        self._happenings = happenings
        self._reactions = reactions
        self._discoverables = discoverables
        self._joint_actions = joint_actions
        self._person_interactions = {declared.interaction_id: declared for declared in person_interactions}
        self._ending = ending
        self._world_rules = world_rules
        self._refusal_texts = refusal_texts
        self._built_in_action_perceptions = built_in_action_perceptions
        self._action_texts = action_texts
        self._surroundings_texts = surroundings_texts
        self._clock_wording = clock_wording
        self._belongings_texts = belongings_texts
        self._group_decision_texts = group_decision_texts
        self._search_texts = search_texts
        self._name_learning_texts = name_learning_texts
        self._world_map_wording = world_map_wording
        self._choice_descriptions = choice_descriptions
        self._working_memory_texts = working_memory_texts
        self._world_words = world_words
        self._weather = weather
        self._day_night = day_night
        self._initial_stage = initial_stage
        self._introduction = introduction
        self._briefing_headings = briefing_headings
        self._monster_health = monster_health
        self._monster_doing = monster_doing
        self._monster_perceptions = monster_perceptions
        self._monster_perceptions_by_spec = {
            declared.spec: declared.over(monster_perceptions) for declared in monster_perceptions_by_spec
        }
        self._person_perceptions = person_perceptions
        self._monster_presences = {declared.spawn: declared for declared in monster_presences}
        self._warnings = warnings

    @classmethod
    def compose(
        cls,
        nouns: DeclaredNouns,
        object_interactions: Iterable[ObjectInteractionDeclaration],
        item_interactions: Iterable[ItemInteractionDeclaration],
        item_uses: Iterable[ItemUseDeclaration],
        section_accesses: Iterable[SectionAccessDeclaration],
        passage_traversals: Iterable[PassageTraversalDeclaration],
        world_stage_effects: Iterable[WorldStageEffectsDeclaration],
        object_looks: Iterable[ObjectLooksDeclaration],
        group_decision_rules: Iterable[GroupDecisionRulesDeclaration],
        happenings: Iterable[HappeningDeclaration],
        reactions: Iterable[ReactionDeclaration],
        discoverables: Iterable[DiscoverableDeclaration],
        joint_actions: Iterable[JointActionDeclaration],
        person_interactions: Iterable[InteractionDeclaration],
        ending: WorldEndingDeclaration,
        world_rules: WorldRules,
        refusal_texts: RefusalTexts,
        built_in_action_perceptions: BuiltInActionPerceptions,
        action_texts: ActionTexts,
        surroundings_texts: SurroundingsTexts,
        clock_wording: ClockWording,
        belongings_texts: BelongingsTexts,
        group_decision_texts: GroupDecisionTexts,
        search_texts: SearchTexts,
        name_learning_texts: NameLearningTexts,
        world_map_wording: WorldMapWording,
        choice_descriptions: ChoiceDescriptions,
        working_memory_texts: WorkingMemoryTexts,
        world_words: WorldWords,
        weather: WeatherDeclaration | NoWeather,
        day_night: DayNightDeclaration | NoDayNight,
        initial_stage: WorldStageDeclaration | NoWorldStages,
        introduction: WorldIntroduction,
        briefing_headings: BriefingHeadings,
        monster_health: MonsterHealthTexts,
        monster_doing: MonsterDoingTexts,
        monster_perceptions: MonsterPerceptions,
        person_perceptions: PersonPerceptions,
        monster_perceptions_by_spec: Iterable[MonsterPerceptionsDeclaration] = (),
        monster_presences: Iterable[MonsterPresenceDeclaration] = (),
        distant_views: Iterable[DistantViewsDeclaration] = (),
    ) -> WorldDesign:
        object_interactions = tuple(object_interactions)
        item_interactions = tuple(item_interactions)
        item_uses = tuple(item_uses)
        section_accesses = tuple(section_accesses)
        passage_traversals = tuple(passage_traversals)
        world_stage_effects = tuple(world_stage_effects)
        object_looks = tuple(object_looks)
        distant_views = tuple(distant_views)
        monster_presences = tuple(monster_presences)
        group_decision_rules = tuple(group_decision_rules)
        happenings = tuple(happenings)
        reactions = tuple(reactions)
        discoverables = tuple(discoverables)
        joint_actions = tuple(joint_actions)
        person_interactions = tuple(person_interactions)

        review = WorldDesignReview(DeclaredWorldTime.of(initial_stage, day_night, weather), world_rules)
        for declared in object_interactions:
            review.interaction(
                RulePlacement.in_action(
                    design_location(
                        "object_interaction", declared.obj.object_id, declared.interaction.interaction_id, field=""
                    ),
                    _declared_arguments(declared.interaction),
                ),
                declared.interaction,
            )
        for on_item in item_interactions:
            review.interaction(
                RulePlacement.in_action(
                    design_location(
                        "item_interaction",
                        on_item.item_spec.item_spec_id,
                        on_item.interaction.interaction_id,
                        field="",
                    ),
                    _declared_arguments(on_item.interaction),
                ),
                on_item.interaction,
            )
        for interaction in person_interactions:
            review.person_interaction(
                RulePlacement.in_person_interaction(
                    design_location("person_interaction", interaction.interaction_id, field=""),
                    _declared_arguments(interaction),
                ),
                interaction,
            )
        for use in item_uses:
            review.effect(
                RulePlacement.in_action(
                    design_location("item_use", use.item_spec.item_spec_id, field="effect"), frozenset()
                ),
                use.effect,
            )
        for access in section_accesses:
            placement = RulePlacement.in_action(
                design_location("section_access", access.section.section_id, field=""), frozenset()
            )
            review.precondition(placement.at_field("entry_condition"), access.entry_condition)
            review.author_text(placement.at_field("enter_text"), access.enter_text, ActionTextKey.ENTER_SECTION)
            review.author_text(placement.at_field("leave_text"), access.leave_text, ActionTextKey.LEAVE_SECTION)
            review.section_access_perception(placement.at_field("perceived_as"), access.perceived_as)
        for traversal in passage_traversals:
            review.precondition(
                RulePlacement.in_action(
                    design_location("passage_traversal", traversal.passage.passage_id, field="condition"), frozenset()
                ),
                traversal.condition,
            )
        for discoverable in discoverables:
            placement = RulePlacement.in_action(
                design_location("discoverable", discoverable.discoverable_id, field=""), frozenset()
            )
            review.discoverable(placement, discoverable)
        for stage_effects in world_stage_effects:
            placement = RulePlacement.in_world(
                design_location("world_stage_effects", stage_effects.stage.stage_id, field="")
            )
            review.effect(placement.at_field("when_entered"), stage_effects.when_entered)
            review.effect(placement.at_field("when_left"), stage_effects.when_left)
        for rules in group_decision_rules:
            location = design_location("group_decision_rules", rules.decision.decision_id, field="")
            placement = RulePlacement.in_world(location)
            review.requirements(placement.at_field("voters"), rules.voters.requirements())
            review.requirements(placement.at_field("choices"), rules.choices.requirements())
            review.effect(RulePlacement.in_group_decision_result(location).at_field("when_decided"), rules.when_decided)
            review.effect(placement.at_field("when_undecided"), rules.when_undecided)
        for phase in day_night.declared_phases():
            location = replace(_WORLD_LOCATION, field=f"time.day_night.phases.{phase.name.value}.audience")
            placement = RulePlacement.in_world(location)
            review.requirements(placement, phase.audience.requirements())
        for happening in happenings:
            placement = RulePlacement.in_world(design_location("happening", happening.happening_id, field=""))
            review.condition(placement.at_field("condition"), happening.condition)
            review.effect(placement.at_field("effect"), happening.effect)
            review.notice(placement.at_field("notice"), happening.notice)
        for reaction in reactions:
            placement = RulePlacement.in_world(design_location("reaction", reaction.reaction_id, field=""))
            review.condition(placement.at_field("condition"), reaction.condition)
            review.effect(placement.at_field("when_becomes_true"), reaction.when_becomes_true)
            review.effect(placement.at_field("when_becomes_false"), reaction.when_becomes_false)
        for joint in joint_actions:
            placement = RulePlacement.in_joint_action_settlement(
                design_location("joint_action", joint.joint_id, field="")
            )
            review.effect(placement.at_field("on_complete"), joint.on_complete)
            review.effect(placement.at_field("on_timeout"), joint.on_timeout)
            review.notice(placement.at_field("complete_notice"), joint.complete_notice)
            review.notice(placement.at_field("timeout_notice"), joint.timeout_notice)
        ending.reviewed_by(review)
        for declared_looks in object_looks:
            for index, look in enumerate(declared_looks.looks):
                placement = RulePlacement.in_object_look(
                    design_location("object_looks", declared_looks.object_id, field=f"looks[{index}]")
                )
                review.condition(placement, look.when)
                review.requirements(placement.at_field(f"looks[{index}].text"), look.text.requirements())
        for declared_views in distant_views:
            for index, view in enumerate(declared_views.views):
                review.condition(
                    RulePlacement.in_distant_view(
                        design_location("distant_views", declared_views.spot_id, field=f"distant_views[{index}]")
                    ),
                    view.when,
                )
        for presence in monster_presences:
            review.requirements(
                RulePlacement.in_monster_presence(_monster_spawn_location(presence.spawn, "present_while")),
                presence.present_while.requirements(),
            )

        review.flaws += world_rules.design_flaws(replace(_WORLD_LOCATION, field="world_rules"))
        review.flaws += built_in_action_perceptions.flaws_for(
            world_rules, replace(_WORLD_LOCATION, field="built_in_action_perceptions")
        )
        review.flaws += one_per_noun_flaws(
            "section",
            "section_access",
            "section",
            [section.section_id for section in nouns.all_sections()],
            [access.section.section_id for access in section_accesses],
        )
        review.flaws += one_per_noun_flaws(
            "group_decision",
            "group_decision_rules",
            "decision",
            [decision.decision_id for decision in nouns.all_group_decisions()],
            [rules.decision.decision_id for rules in group_decision_rules],
        )
        review.flaws += labels_alike_flaws(
            (
                design_location(
                    "object_interaction", d.obj.object_id, d.interaction.interaction_id, field="display_label"
                ),
                d.obj.object_id,
                d.interaction.display_label.text,
            )
            for d in object_interactions
        )
        review.flaws += labels_alike_flaws(
            (
                design_location(
                    "item_interaction", d.item_spec.item_spec_id, d.interaction.interaction_id, field="display_label"
                ),
                d.item_spec.item_spec_id,
                d.interaction.display_label.text,
            )
            for d in item_interactions
        )
        review.flaws += labels_alike_flaws(
            (
                design_location("person_interaction", i.interaction_id, field="display_label"),
                "person",
                i.display_label.text,
            )
            for i in person_interactions
        )
        review.flaws += duplicate_flaws(
            "object_interaction",
            [(declared.obj.object_id, declared.interaction.interaction_id) for declared in object_interactions],
            "interaction",
        )
        review.flaws += duplicate_flaws(
            "item_interaction",
            [(on_item.item_spec.item_spec_id, on_item.interaction.interaction_id) for on_item in item_interactions],
            "interaction",
        )
        review.flaws += duplicate_flaws("item_use", [(use.item_spec.item_spec_id,) for use in item_uses], "item_spec")
        review.flaws += duplicate_flaws(
            "person_interaction",
            [(interaction.interaction_id,) for interaction in person_interactions],
            "interaction_id",
        )
        review.flaws += duplicate_flaws(
            "passage_traversal", [(traversal.passage.passage_id,) for traversal in passage_traversals], "passage"
        )
        review.flaws += duplicate_flaws(
            "world_stage_effects", [(stage_effects.stage.stage_id,) for stage_effects in world_stage_effects], "stage"
        )
        review.flaws += duplicate_flaws(
            "object_looks", [(declared_looks.object_id,) for declared_looks in object_looks], "object_id"
        )
        review.flaws += [
            flaw
            for declared_looks in object_looks
            for flaw in nouns.object_flaws_if_unknown(
                declared_looks.object_id, design_location("object_looks", declared_looks.object_id, field="object_id")
            )
        ]
        review.flaws += duplicate_flaws(
            "distant_views", [(declared_views.spot_id,) for declared_views in distant_views], "spot_id"
        )
        review.flaws += [
            flaw
            for declared_views in distant_views
            for flaw in nouns.spot_flaws_if_unknown(
                declared_views.spot_id, design_location("distant_views", declared_views.spot_id, field="spot_id")
            )
        ]
        review.flaws += duplicate_flaws(
            "happening", [(happening.happening_id,) for happening in happenings], "happening_id"
        )
        review.flaws += duplicate_flaws("reaction", [(reaction.reaction_id,) for reaction in reactions], "reaction_id")
        review.flaws += duplicate_flaws(
            "discoverable", [(discoverable.discoverable_id,) for discoverable in discoverables], "discoverable_id"
        )
        review.flaws += duplicate_flaws("joint_action", [(joint.joint_id,) for joint in joint_actions], "joint_id")
        declared_on_objects = {
            (declared.obj.object_id, declared.interaction.interaction_id) for declared in object_interactions
        }
        for joint in joint_actions:
            for index, (object_id, interaction_id) in enumerate(joint.required):
                if (object_id, interaction_id) not in declared_on_objects:
                    review.flaws.append(
                        DesignFlaw(
                            design_location("joint_action", joint.joint_id, field=f"required[{index}]"),
                            f"object {object_id.value!r} has no interaction {interaction_id.value!r}",
                        )
                    )

        review.flags(nouns.all_flags())
        review.group_decisions(nouns.all_group_decisions())
        review.happenings(happening.happening_id for happening in happenings)

        closed_to_monsters = {
            traversal.passage.passage_id for traversal in passage_traversals if traversal.keeps_monsters_out()
        }
        monster_ways = [passage for passage in nouns.all_passages() if passage.passage_id not in closed_to_monsters]
        for spawn in nouns.all_monster_spawns():
            review.flaws += spawn.disconnected_territory_flaws(
                partial(_monster_spawn_location, spawn.spawn_id), monster_ways
            )

        if review.flaws:
            raise WorldDesignFlawsException(review.flaws)
        return cls(
            nouns=nouns,
            object_interactions=object_interactions,
            item_interactions=item_interactions,
            item_uses=item_uses,
            section_accesses=section_accesses,
            passage_traversals=passage_traversals,
            world_stage_effects=world_stage_effects,
            object_looks=object_looks,
            group_decision_rules=group_decision_rules,
            happenings=happenings,
            reactions=reactions,
            discoverables=discoverables,
            joint_actions=joint_actions,
            person_interactions=person_interactions,
            ending=ending,
            world_rules=world_rules,
            refusal_texts=refusal_texts,
            built_in_action_perceptions=built_in_action_perceptions,
            action_texts=action_texts,
            surroundings_texts=surroundings_texts,
            clock_wording=clock_wording,
            belongings_texts=belongings_texts,
            group_decision_texts=group_decision_texts,
            search_texts=search_texts,
            name_learning_texts=name_learning_texts,
            world_map_wording=world_map_wording,
            choice_descriptions=choice_descriptions,
            working_memory_texts=working_memory_texts,
            world_words=world_words,
            weather=weather,
            day_night=day_night,
            initial_stage=initial_stage,
            introduction=introduction,
            briefing_headings=briefing_headings,
            monster_health=monster_health,
            monster_doing=monster_doing,
            monster_perceptions=monster_perceptions,
            monster_perceptions_by_spec=tuple(monster_perceptions_by_spec),
            person_perceptions=person_perceptions,
            monster_presences=monster_presences,
            warnings=tuple(review.warnings),
            distant_views=distant_views,
        )

    @property
    def nouns(self) -> DeclaredNouns:
        return self._nouns

    @property
    def world_rules(self) -> WorldRules:
        return self._world_rules

    @property
    def ending(self) -> WorldEndingDeclaration:
        return self._ending

    @property
    def introduction(self) -> WorldIntroduction:
        return self._introduction

    @property
    def briefing_headings(self) -> BriefingHeadings:
        return self._briefing_headings

    @property
    def refusal_texts(self) -> RefusalTexts:
        return self._refusal_texts

    @property
    def built_in_action_perceptions(self) -> BuiltInActionPerceptions:
        return self._built_in_action_perceptions

    @property
    def action_texts(self) -> ActionTexts:
        return self._action_texts

    @property
    def surroundings_texts(self) -> SurroundingsTexts:
        return self._surroundings_texts

    @property
    def monster_health(self) -> MonsterHealthTexts:
        return self._monster_health

    @property
    def monster_doing(self) -> MonsterDoingTexts:
        return self._monster_doing

    def monster_perceptions_of(self, spec: MonsterSpecId) -> MonsterPerceptions:
        return self._monster_perceptions_by_spec.get(spec, self._monster_perceptions)

    def group_decision_started_stimuli(
        self, started: GroupDecisionStartedEvent, facts: WorldFacts
    ) -> tuple[Stimulus, ...]:
        return started.notice.announced(
            started.called_by,
            started.missing,
            self._group_decision_texts.name_separator,
            frozenset(facts.people()),
            facts.now(),
        )

    def ballot_cast_stimuli(self, cast: BallotCastEvent, facts: WorldFacts) -> tuple[Stimulus, ...]:
        return self._group_decision_texts.ballot_cast_to(cast.voter, cast.voters, cast.yet_to_cast, facts.now())

    def choice_withdrawn_stimuli(self, withdrawn: ChoiceWithdrawnEvent, facts: WorldFacts) -> tuple[Stimulus, ...]:
        return self._group_decision_texts.choice_withdrawn_to(withdrawn.choice, withdrawn.returned_to, facts.now())

    def group_decision_reached_stimuli(
        self, reached: GroupDecisionReachedEvent, facts: WorldFacts
    ) -> tuple[Stimulus, ...]:
        rules = self.group_decision_rules(reached.decision_id)
        return (
            rules.announced_when_decided(
                reached.chosen, reached.ballots, self._group_decision_texts, frozenset(facts.people()), facts.now()
            ),
        )

    def group_decision_unresolved_stimuli(
        self, unresolved: GroupDecisionUnresolvedEvent, facts: WorldFacts
    ) -> tuple[Stimulus, ...]:
        rules = self.group_decision_rules(unresolved.decision_id)
        return (
            rules.announced_when_undecided(
                unresolved.ballots, self._group_decision_texts, frozenset(facts.people()), facts.now()
            ),
        )

    def presence_of(self, spawn: MonsterSpawnId) -> MonsterPresenceDeclaration:
        return self._monster_presences.get(spawn, MonsterPresenceDeclaration(spawn, AlwaysPresent()))

    def monster_spawned_stimuli(self, spawned: MonsterSpawnedEvent, facts: WorldFacts) -> tuple[Stimulus, ...]:
        home = self._nouns.monster_spawn_of(spawned.spawn).home
        called = facts.monster_spawn_records().called(spawned.monster, self._nouns)
        return self.monster_perceptions_of(spawned.spec).emerged_at(home, spawned.monster, called, spawned.at)

    def monster_left_world_stimuli(self, left: MonsterLeftWorldEvent, facts: WorldFacts) -> tuple[Stimulus, ...]:
        # 死骸に消えた文を使うと、生きて逃げたと読める (#2602)
        if left.was_dead or isinstance(left.left_from, NotAtSpot):
            return ()
        called = facts.monster_spawn_records().called(left.monster, self._nouns)
        return self.monster_perceptions_of(left.spec).vanished_from(
            left.left_from, left.light_before, left.monster, called, left.at
        )

    def monster_died_stimuli(self, died: MonsterDiedEvent, facts: WorldFacts) -> tuple[Stimulus, ...]:
        where = facts.whereabouts().spot_standing_on(MonsterBody(died.monster))
        called = facts.monster(died.monster).called(self._nouns)
        return self.monster_perceptions_of(died.spec).died_at(where, died.killed_by, called, died.at)

    def person_fell_stimuli(self, fell: PersonFellEvent, facts: WorldFacts) -> tuple[Stimulus, ...]:
        where = facts.whereabouts().spot_of(PersonBody(fell.person))
        return self._person_perceptions.fell_at(where, fell.person, fell.fell_at)

    def person_died_stimuli(self, died: PersonDiedEvent, facts: WorldFacts) -> tuple[Stimulus, ...]:
        where = facts.whereabouts().spot_of(PersonBody(died.person))
        return self._person_perceptions.died_at(where, died.person, died.died_at, died.how)

    def status_effect_began_stimuli(self, added: StatusEffectAddedEvent, facts: WorldFacts) -> tuple[Stimulus, ...]:
        if isinstance(added.replaced, StatusEffect) or not added.felt:
            return ()
        return (added.effect.declaration.began_in(added.person, facts.now()),)

    def status_effect_ended_stimuli(self, ended: StatusEffectExpiredEvent, facts: WorldFacts) -> tuple[Stimulus, ...]:
        if not ended.felt:
            return ()
        return (ended.effect.declaration.ended_in(ended.person, facts.now()),)

    def monster_attacked_stimuli(self, attacked: MonsterAttackedPersonEvent, facts: WorldFacts) -> tuple[Stimulus, ...]:
        where = facts.whereabouts().spot_standing_on(MonsterBody(attacked.monster))
        called = facts.monster(attacked.monster).called(self._nouns)
        return self.monster_perceptions_of(attacked.spec).attacked_at(
            where, attacked.person, attacked.monster, called, attacked.at
        )

    def monster_state_changed_stimuli(
        self, changed: MonsterStateChangedEvent, facts: WorldFacts
    ) -> tuple[Stimulus, ...]:
        if not changed.began_fleeing():
            return ()
        monster = facts.monster(changed.monster)
        # 逃げると決めた tick のうちに歩き出すので、確定のあとには通路の上にいることがある。身を翻したのは出発した場所
        where = facts.whereabouts().location_of(MonsterBody(changed.monster)).spot_last_stood_on()
        return self.monster_perceptions_of(monster.spec_id()).fled_at(
            where, changed.monster, monster.called(self._nouns), changed.at
        )

    def orientation(self) -> Orientation:
        return self._briefing_headings.orientation(self._introduction, self.world_map_text(), self._ending)

    def arrival_stimuli(
        self, where: SpotId, arriving: Occupant, origin: CameThrough | Teleported, at: WorldTick, facts: WorldFacts
    ) -> tuple[Stimulus, ...]:
        if isinstance(arriving, MonsterBody):
            return self._monster_appeared(where, arriving, origin, at, facts)
        if isinstance(origin, Teleported) and not facts.vitals(arriving.person).can_act():
            # 作者の見え方は本人が動いて出てくる姿なので、倒れた体や去った人が移されたときに見せると嘘になる
            return ()
        seen = self._built_in_action_perceptions.arrival_seen_at(where, arriving, origin, self._nouns, at)
        if isinstance(origin, Teleported):
            return seen
        names = {"destination": self._nouns.spot_of(where).name}
        people = {"actor": arriving.person}
        completion = OwnActionCompletion(
            person=arriving.person,
            text=self._built_in_action_perceptions.arrival_known_to_arriver.about_named(people, names),
            at=at,
        )
        return (completion, *seen)

    def _monster_appeared(
        self, where: SpotId, arriving: MonsterBody, origin: CameThrough | Teleported, at: WorldTick, facts: WorldFacts
    ) -> tuple[Stimulus, ...]:
        if isinstance(origin, Teleported):
            return ()
        # 着いた tick のうちに条件が外れたモンスターは、届けるときにはもう個体が無いので、湧きの帳簿に聞く
        records = facts.monster_spawn_records()
        return self.monster_perceptions_of(records.spec_of(arriving.monster, self._nouns)).appeared_at(
            where,
            self._nouns.spot_of(origin.spot).name,
            arriving.monster,
            records.called(arriving.monster, self._nouns),
            at,
        )

    def departure_stimuli(
        self, leaving: Occupant, route: Route, at: WorldTick, facts: WorldFacts
    ) -> tuple[Stimulus, ...]:
        # 人が去る姿は、去った行為 (移動の知覚) が届ける
        if not isinstance(leaving, MonsterBody):
            return ()
        monster = facts.monster(leaving.monster)
        return self.monster_perceptions_of(monster.spec_id()).left_from(
            route.start,
            self._nouns.spot_of(route.end_of_passage(0)).name,
            leaving.monster,
            monster.called(self._nouns),
            at,
        )

    def ways_for_monsters(self, facts: WorldFacts) -> MonsterWays:
        return _WaysForMonsters(self, facts)

    def passable_for_monsters(self, facts: WorldFacts) -> frozenset[PassageId]:
        passages = facts.passages()
        trigger = WorldTimePassing(facts.now())
        return frozenset(
            passage.passage_id
            for passage in self._nouns.all_passages()
            if passages.is_traversable(passage) and self._lets_monsters_through(passage.passage_id, facts, trigger)
        )

    def _lets_monsters_through(self, passage: PassageId, facts: WorldFacts, trigger: WorldTimePassing) -> bool:
        if passage in self._passages_closed_to_monsters:
            return False
        return self.passage_traversal(passage).holds(facts, trigger)

    def world_map_text(self) -> str | None:
        if not self._introduction.shows_world_map:
            return None
        return WorldMap.drawn_from(self._nouns).written_with(self._world_map_wording, self._day_night)

    @property
    def choice_descriptions(self) -> ChoiceDescriptions:
        return self._choice_descriptions

    @property
    def working_memory_texts(self) -> WorkingMemoryTexts:
        return self._working_memory_texts

    @property
    def clock_wording(self) -> ClockWording:
        return self._clock_wording

    @property
    def belongings_texts(self) -> BelongingsTexts:
        return self._belongings_texts

    @property
    def search_texts(self) -> SearchTexts:
        return self._search_texts

    @property
    def name_learning_texts(self) -> NameLearningTexts:
        return self._name_learning_texts

    @property
    def world_words(self) -> WorldWords:
        return self._world_words

    @property
    def weather(self) -> WeatherDeclaration | NoWeather:
        return self._weather

    @property
    def day_night(self) -> DayNightDeclaration | NoDayNight:
        return self._day_night

    def interaction_on_object(self, obj: ObjectId, interaction: InteractionId) -> InteractionDeclaration:
        if (obj, interaction) not in self._object_interactions:
            raise UndeclaredVerbException(f"object {obj.value!r} has no interaction {interaction.value!r}")
        return self._object_interactions[(obj, interaction)]

    def interaction_on_item(self, item_spec: ItemSpecId, interaction: InteractionId) -> InteractionDeclaration:
        if (item_spec, interaction) not in self._item_interactions:
            raise UndeclaredVerbException(f"item {item_spec.value!r} has no interaction {interaction.value!r}")
        return self._item_interactions[(item_spec, interaction)]

    def interactions_on_object(self, obj: ObjectId) -> tuple[InteractionDeclaration, ...]:
        return tuple(declared for (on, _), declared in self._object_interactions.items() if on == obj)

    def interactions_on_item(self, item_spec: ItemSpecId) -> tuple[InteractionDeclaration, ...]:
        return tuple(declared for (on, _), declared in self._item_interactions.items() if on == item_spec)

    def use_of_item(self, item_spec: ItemSpecId) -> ItemUseDeclaration | NotUsable:
        return self._item_uses.get(item_spec, NotUsable())

    def is_usable(self, item_spec: ItemSpecId) -> bool:
        return item_spec in self._item_uses

    def section_access(self, section: SpotSectionId) -> SectionAccessDeclaration:
        if section not in self._section_accesses:
            raise UndeclaredVerbException(f"section {section.value!r} has no access declared")
        return self._section_accesses[section]

    def passage_traversal(self, passage: PassageId) -> Condition:
        return self._passage_traversals.get(passage, _ALWAYS)

    def take_effect_of_world_progress(self, facts: WorldFacts, world: WorldAggregates) -> None:
        self._world_progress_effects.take_effect(facts, world)

    def world_stage_effects(self, stage: WorldStageId) -> WorldStageEffectsDeclaration:
        if stage in self._world_stage_effects:
            return self._world_stage_effects[stage]
        return WorldStageEffectsDeclaration(
            stage=self._nouns.world_stage_of(stage), when_entered=NoEffect(), when_left=NoEffect()
        )

    def looks_of(self, obj: ObjectId) -> ObjectLooksDeclaration:
        return self._object_looks.get(obj, ObjectLooksDeclaration(object_id=obj, looks=()))

    def distant_views_of(self, spot: SpotId) -> DistantViewsDeclaration:
        return self._distant_views.get(spot, DistantViewsDeclaration(spot_id=spot, views=()))

    def group_decision_rules(self, decision: GroupDecisionId) -> GroupDecisionRulesDeclaration:
        if decision not in self._group_decision_rules:
            raise UndeclaredVerbException(f"group decision {decision.value!r} has no rules declared")
        return self._group_decision_rules[decision]

    def person_interaction(self, interaction: InteractionId) -> InteractionDeclaration:
        if interaction not in self._person_interactions:
            raise UndeclaredVerbException(f"no interaction {interaction.value!r} is declared on people")
        return self._person_interactions[interaction]

    def person_interactions(self) -> tuple[InteractionDeclaration, ...]:
        return tuple(self._person_interactions.values())

    def happenings(self) -> tuple[HappeningDeclaration, ...]:
        return self._happenings

    def happening(self, happening: HappeningId) -> HappeningDeclaration:
        for declared in self._happenings:
            if declared.happening_id == happening:
                return declared
        raise UndeclaredVerbException(f"no happening {happening.value!r} is declared")

    def joint_actions(self) -> tuple[JointActionDeclaration, ...]:
        return self._joint_actions

    def joint_action(self, joint: JointActionId) -> JointActionDeclaration:
        for declared in self._joint_actions:
            if declared.joint_id == joint:
                return declared
        raise UndeclaredVerbException(f"no joint action {joint.value!r} is declared")

    def reactions(self) -> tuple[ReactionDeclaration, ...]:
        return self._reactions

    def discoverables_at(self, spot: SpotId) -> tuple[DiscoverableDeclaration, ...]:
        return tuple(discoverable for discoverable in self._discoverables if discoverable.spot_id == spot)

    def route(self, start: SpotId, destination: SpotId, passable: frozenset[PassageId]) -> Route | NoRoute:
        passages = tuple(passage for passage in self._nouns.all_passages() if passage.passage_id in passable)
        order = {passage.passage_id: index for index, passage in enumerate(passages)}
        frontier: list[tuple[int, int, tuple[int, ...], str]] = [(0, 0, (), start.value)]
        settled: set[str] = set()
        while frontier:
            ticks, count, path, here = heapq.heappop(frontier)
            if here in settled:
                continue
            settled.add(here)
            if here == destination.value and path:
                return Route(start=start, passages=tuple(passages[index] for index in path))
            for passage in passages:
                there = passage.far_end_from(SpotId(here))
                if there is not None:
                    heapq.heappush(
                        frontier,
                        (
                            ticks + passage.travel_ticks.value,
                            count + 1,
                            (*path, order[passage.passage_id]),
                            there.value,
                        ),
                    )
        return NoRoute()

    def initial_world(self) -> InitialWorld:
        return InitialWorld(
            people=self._nouns.starting_people(self._world_rules.person_max_hp, self._world_rules.pack_capacity),
            stage=self._initial_stage,
        )

    def warnings(self) -> tuple[DesignWarning, ...]:
        return self._warnings


def _monster_spawn_location(spawn: MonsterSpawnId, field: str) -> DesignLocation:
    return design_location("monster_spawn", spawn, field=field)


@final
class _WaysForMonsters:
    def __init__(self, design: WorldDesign, facts: WorldFacts) -> None:
        self._design = design
        self._facts = facts
        self._passable: frozenset[PassageId] | None = None
        self._passable_by_territory: dict[frozenset[SpotId], frozenset[PassageId]] = {}

    def route(self, start: SpotId, destination: SpotId, within: frozenset[SpotId]) -> Route | NoRoute:
        return self._design.route(start, destination, self._passable_within(within))

    def neighbours(self, spot: SpotId, within: frozenset[SpotId]) -> tuple[SpotId, ...]:
        passable = self._passable_within(within)
        ends = (
            passage.far_end_from(spot)
            for passage in self._design.nouns.all_passages()
            if passage.passage_id in passable
        )
        return tuple(sorted({end for end in ends if end is not None and end != spot}, key=lambda end: end.value))

    def _passable_within(self, within: frozenset[SpotId]) -> frozenset[PassageId]:
        if within not in self._passable_by_territory:
            passable = self._passable_now()
            self._passable_by_territory[within] = frozenset(
                passage.passage_id
                for passage in self._design.nouns.all_passages()
                if passage.passage_id in passable and set(passage.ends) <= within
            )
        return self._passable_by_territory[within]

    def _passable_now(self) -> frozenset[PassageId]:
        # モンスターが道を探すときに初めて通れる通路を確かめる。モンスターのいない世界や動かない tick では条件を読まない
        if self._passable is None:
            self._passable = self._design.passable_for_monsters(self._facts)
        return self._passable
