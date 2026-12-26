from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import final

from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
from ai_rpg_world.game_world.domain.declaration.progress import WorldStageDeclaration
from ai_rpg_world.game_world.domain.declaration.progress.no_world_stages import NoWorldStages
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.design_flaw import DesignWarning
from ai_rpg_world.game_world.domain.exception.world_design_exception import WorldDesignFlawsException
from ai_rpg_world.game_world.domain.value_object import PersonId
from ai_rpg_world.game_world.infrastructure.scenario import world_reader
from ai_rpg_world.game_world.infrastructure.scenario.character_briefing import CharacterBriefing
from ai_rpg_world.game_world.infrastructure.scenario.condition_reader import ConditionReader
from ai_rpg_world.game_world.infrastructure.scenario.declared_names import DeclaredNames
from ai_rpg_world.game_world.infrastructure.scenario.effect_reader import EffectReader
from ai_rpg_world.game_world.infrastructure.scenario.noun_reader import NounReader, ReadNouns
from ai_rpg_world.game_world.infrastructure.scenario.perception_reader import PerceptionReader
from ai_rpg_world.game_world.infrastructure.scenario.scenario_defaults import ScenarioDefaults
from ai_rpg_world.game_world.infrastructure.scenario.scenario_layout import YamlPath
from ai_rpg_world.game_world.infrastructure.scenario.scenario_origins import ScenarioOrigins
from ai_rpg_world.game_world.infrastructure.scenario.scenario_source import read_scenario_source
from ai_rpg_world.game_world.infrastructure.scenario.verb_reader import VerbReader
from ai_rpg_world.game_world.infrastructure.scenario.yaml_node import FlawCollector, Unreadable, YamlFields, YamlNode

_TOP_FIELDS = (
    "introduction",
    "rules",
    "time",
    "flags",
    "groupings",
    "spots",
    "passages",
    "item_specs",
    "characters",
    "world_stages",
    "initial_stage",
    "group_decisions",
    "outcomes",
    "monster_kinds",
    "monster_spawns",
    "status_effects",
    "monster_health",
    "monster_doing",
    "monster_perceptions",
    "person_perceptions",
    "happenings",
    "reactions",
    "person_interactions",
    "ending",
    "refusal_texts",
    "built_in_action_perceptions",
    "action_texts",
    "interaction_texts",
    "surroundings_texts",
    "clock",
    "belongings_texts",
    "group_decision_texts",
    "search_texts",
    "name_learning_texts",
    "world_map",
    "choice_descriptions",
    "working_memory_texts",
    "world_words",
    "briefing_headings",
    "defaults",
    "perception_defaults",
)


@final
@dataclass(frozen=True)
class LoadedScenario:
    design: WorldDesign
    beings: Mapping[PersonId, Mapping[str, object]]
    briefings: Mapping[PersonId, CharacterBriefing]
    warnings: tuple[DesignWarning, ...]


def load_scenario(scenario: Path) -> LoadedScenario:
    source = read_scenario_source(scenario)
    if source.flaws:
        raise WorldDesignFlawsException(source.flaws)
    collector = FlawCollector(source.origins)
    try:
        return _loaded(source.value, source.origins, collector)
    except Unreadable as unreadable:
        collector.record((unreadable.flaw,))
        raise WorldDesignFlawsException(collector.flaws) from unreadable


def _loaded(value: object, origins: ScenarioOrigins, collector: FlawCollector) -> LoadedScenario:
    root = YamlNode(value, YamlPath.root())
    fields = collector.attempt(lambda: root.fields(*_TOP_FIELDS))
    if fields is None:
        raise WorldDesignFlawsException(collector.flaws)
    defaults = collector.attempt(lambda: ScenarioDefaults(fields.nested("defaults")))
    if defaults is None:
        raise WorldDesignFlawsException(collector.flaws)
    read_nouns = NounReader(defaults, collector).read(fields)
    nouns = _declared_nouns(read_nouns, collector)
    if nouns is None:
        raise WorldDesignFlawsException(collector.flaws)
    loading = _ScenarioLoading(fields, defaults, read_nouns, nouns, origins, collector)
    design = loading.compose()
    return LoadedScenario(
        design=design,
        beings=MappingProxyType({person: MappingProxyType(being) for person, being in read_nouns.beings.items()}),
        briefings=MappingProxyType(dict(read_nouns.briefings)),
        warnings=(*loading.warnings, *(origins.located_warning(warning) for warning in design.warnings())),
    )


def _declared_nouns(read_nouns: ReadNouns, collector: FlawCollector) -> DeclaredNouns | None:
    while True:
        try:
            return read_nouns.declared()
        except WorldDesignFlawsException as flawed:
            collector.record(flawed.flaws)
            flawed_nouns = {(flaw.location.declaration, flaw.location.name) for flaw in flawed.flaws}
            if not read_nouns.leave_out(flawed_nouns):
                return None


class _ScenarioLoading:
    def __init__(
        self,
        fields: YamlFields,
        defaults: ScenarioDefaults,
        read_nouns: ReadNouns,
        nouns: DeclaredNouns,
        origins: ScenarioOrigins,
        collector: FlawCollector,
    ) -> None:
        self._origins = origins
        self._fields = fields
        self._defaults = defaults
        self._nouns = nouns
        self._collector = collector
        self.warnings: list[DesignWarning] = []
        names = DeclaredNames(nouns, frozenset(read_nouns.unreadable), origins)
        self._names = names
        self._conditions = ConditionReader(
            names,
            lambda: world_reader.group_decision_texts(fields.required("group_decision_texts")).name_separator,
        )
        self._perceptions = PerceptionReader(
            defaults, fields.nested("perception_defaults"), names, self._conditions, self.warnings, origins
        )
        self._effects = EffectReader(
            names,
            self._conditions,
            self._perceptions,
            lambda decision: self._verbs.group_decision_start(decision, fields.nested("group_decisions")),
        )
        self._verbs = VerbReader(defaults, names, self._conditions, self._effects, self._perceptions, collector)

    def compose(self) -> WorldDesign:
        verbs = self._verbs.read(self._fields)
        collector = self._collector
        time_fields = collector.attempt(lambda: self._fields.required("time").fields("day_night", "weather"))
        rules = collector.attempt(lambda: world_reader.world_rules(self._fields.required("rules")))
        refusal_texts = collector.attempt(lambda: world_reader.refusal_texts(self._fields.required("refusal_texts")))
        built_in = collector.attempt(
            lambda: world_reader.built_in_action_perceptions(
                self._fields.required("built_in_action_perceptions"), self._perceptions
            )
        )
        action_texts = collector.attempt(lambda: world_reader.action_texts(self._fields.required("action_texts")))
        interaction_texts = collector.attempt(
            lambda: world_reader.interaction_texts(self._fields.required("interaction_texts"))
        )
        clock_wording = collector.attempt(lambda: world_reader.clock_wording(self._fields.required("clock")))
        belongings_texts = collector.attempt(
            lambda: world_reader.belongings_texts(self._fields.required("belongings_texts"))
        )
        group_decision_texts = collector.attempt(
            lambda: world_reader.group_decision_texts(self._fields.required("group_decision_texts"))
        )
        search_texts = collector.attempt(lambda: world_reader.search_texts(self._fields.required("search_texts")))
        name_learning_texts = collector.attempt(
            lambda: world_reader.name_learning_texts(self._fields.required("name_learning_texts"))
        )
        world_map_wording = collector.attempt(
            lambda: world_reader.world_map_wording(self._fields.required("world_map"))
        )
        choice_descriptions = collector.attempt(
            lambda: world_reader.choice_descriptions(self._fields.required("choice_descriptions"))
        )
        working_memory_texts = collector.attempt(
            lambda: world_reader.working_memory_texts(self._fields.required("working_memory_texts"))
        )
        world_words = collector.attempt(lambda: world_reader.world_words(self._fields.required("world_words")))
        surroundings_texts = collector.attempt(
            lambda: world_reader.surroundings_texts(self._fields.required("surroundings_texts"))
        )
        monster_health = collector.attempt(lambda: world_reader.monster_health(self._fields.required("monster_health")))
        monster_doing = collector.attempt(lambda: world_reader.monster_doing(self._fields.required("monster_doing")))
        monster_perceptions = collector.attempt(
            lambda: self._perceptions.monster_perceptions(self._fields.required("monster_perceptions"))
        )
        person_perceptions = collector.attempt(
            lambda: self._perceptions.person_perceptions(self._fields.required("person_perceptions"))
        )
        introduction = collector.attempt(lambda: world_reader.introduction(self._fields.required("introduction")))
        briefing_headings = collector.attempt(
            lambda: world_reader.briefing_headings(self._fields.required("briefing_headings"))
        )
        ending = collector.attempt(lambda: world_reader.ending(self._fields.optional("ending"), self._conditions))
        initial_stage = collector.attempt(self._initial_stage)
        day_night = (
            None
            if time_fields is None
            else collector.attempt(
                lambda: world_reader.day_night(time_fields.required("day_night"), self._defaults, self._conditions)
            )
        )
        weather = (
            None
            if time_fields is None
            else collector.attempt(lambda: world_reader.weather(time_fields.required("weather"), self._defaults))
        )
        if (
            collector.flaws
            or rules is None
            or refusal_texts is None
            or built_in is None
            or action_texts is None
            or interaction_texts is None
            or surroundings_texts is None
            or clock_wording is None
            or belongings_texts is None
            or group_decision_texts is None
            or search_texts is None
            or name_learning_texts is None
            or world_map_wording is None
            or choice_descriptions is None
            or working_memory_texts is None
            or world_words is None
            or monster_health is None
            or monster_doing is None
            or monster_perceptions is None
            or person_perceptions is None
            or introduction is None
            or briefing_headings is None
            or ending is None
            or initial_stage is None
            or day_night is None
            or weather is None
        ):
            raise WorldDesignFlawsException(collector.flaws)
        try:
            return WorldDesign.compose(
                nouns=self._nouns,
                object_interactions=verbs.object_interactions,
                item_interactions=verbs.item_interactions,
                item_uses=verbs.item_uses,
                section_accesses=verbs.section_accesses,
                passage_traversals=verbs.passage_traversals,
                world_stage_effects=verbs.world_stage_effects,
                object_looks=verbs.object_looks,
                distant_views=verbs.distant_views,
                group_decision_rules=verbs.group_decision_rules,
                happenings=verbs.happenings,
                reactions=verbs.reactions,
                discoverables=verbs.discoverables,
                person_interactions=verbs.person_interactions,
                ending=ending,
                world_rules=rules,
                refusal_texts=refusal_texts,
                built_in_action_perceptions=built_in,
                action_texts=action_texts,
                interaction_texts=interaction_texts,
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
                monster_perceptions_by_spec=verbs.monster_perceptions_by_spec,
                monster_presences=verbs.monster_presences,
                person_perceptions=person_perceptions,
            )
        except WorldDesignFlawsException as flawed:
            raise WorldDesignFlawsException(self._origins.located(flaw) for flaw in flawed.flaws) from flawed

    def _initial_stage(self) -> WorldStageDeclaration | NoWorldStages:
        initial = self._fields.optional("initial_stage")
        if initial is None:
            if self._fields.nested("world_stages").entries():
                raise YamlNode(None, self._fields.node.path / "initial_stage").unreadable(
                    "initial_stage is required when world_stages are declared"
                )
            return NoWorldStages()
        return self._names.world_stage(initial)
