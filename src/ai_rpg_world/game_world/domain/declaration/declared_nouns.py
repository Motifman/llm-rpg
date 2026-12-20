from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator
from functools import partial
from typing import Any, Generic, TypeVar

from ai_rpg_world.game_world.domain.declaration.character import (
    CharacterDeclaration,
    GroupDeclaration,
    GroupingDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.initial_world import StartingPerson
from ai_rpg_world.game_world.domain.declaration.monster import (
    MonsterSpawnDeclaration,
    MonsterSpecDeclaration,
    StatusEffectFromAttack,
)
from ai_rpg_world.game_world.domain.declaration.object_and_item import (
    ItemSpecDeclaration,
    ObjectDeclaration,
    ObjectStateKeyDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.progress import (
    FlagDeclaration,
    GroupDecisionDeclaration,
    OutcomeDeclaration,
    WorldStageDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.spot import (
    PassageDeclaration,
    SpotDeclaration,
    SpotSectionDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.status_effect_declaration import StatusEffectDeclaration
from ai_rpg_world.game_world.domain.design_flaw import DesignFlaw, DesignLocation
from ai_rpg_world.game_world.domain.exception.action_exception import UndeclaredNounException
from ai_rpg_world.game_world.domain.exception.world_design_exception import UnknownNameFlaw, WorldDesignFlawsException
from ai_rpg_world.game_world.domain.value_object import (
    HANDS_OF_A_PERSON,
    Capacity,
    DisplayName,
    GroupDecisionId,
    GroupId,
    GroupingId,
    HandsInUse,
    HitPoints,
    ItemSpecId,
    MonsterNumber,
    MonsterSpawnId,
    MonsterSpecId,
    ObjectId,
    OutcomeId,
    PassageId,
    PersonId,
    SpotId,
    SpotSectionId,
    StatusEffectType,
    WorldStageId,
)

_Declaration = TypeVar("_Declaration")


class _DeclaredOfKind(Generic[_Declaration]):
    def __init__(self, kind: str, id_field: str, declarations: Iterable[_Declaration]) -> None:
        self.kind = kind
        self._id_field = id_field
        self._declarations = tuple(declarations)
        self._by_name = {self.name_of(declaration): declaration for declaration in self._declarations}

    def __iter__(self) -> Iterator[_Declaration]:
        return iter(self._declarations)

    def name_of(self, declaration: _Declaration) -> str:
        declared_id: Any = getattr(declaration, self._id_field)
        return str(declared_id.value)

    def get(self, name: str, at: DesignLocation) -> _Declaration:
        if name not in self._by_name:
            raise UnknownNameFlaw(self._unknown(name, at))
        return self._by_name[name]

    def find(self, name: str) -> _Declaration | None:
        return self._by_name.get(name)

    def with_id(self, declared_id: Any) -> _Declaration:
        self.require(declared_id)
        return self._by_name[str(declared_id.value)]

    def require(self, declared_id: Any) -> None:
        name = str(declared_id.value)
        if name not in self._by_name:
            raise UndeclaredNounException(f"{self.kind} {name!r} is not declared")

    def flaws_if_unknown(self, name: str, at: DesignLocation) -> list[DesignFlaw]:
        if name in self._by_name:
            return []
        return [self._unknown(name, at)]

    def duplicated_name_flaws(self) -> list[DesignFlaw]:
        counts = Counter(self.name_of(declaration) for declaration in self._declarations)
        return [
            DesignFlaw(
                DesignLocation(self.kind, name, self._id_field), f"{self.kind} {name!r} is declared more than once"
            )
            for name, count in counts.items()
            if count > 1
        ]

    def location(self, declaration: _Declaration, field: str) -> DesignLocation:
        return DesignLocation(self.kind, self.name_of(declaration), field)

    def _unknown(self, name: str, at: DesignLocation) -> DesignFlaw:
        return DesignFlaw(at, f"{self.kind} {name!r} is not declared")


class DeclaredNouns:
    def __init__(
        self,
        flags: Iterable[FlagDeclaration],
        spots: Iterable[SpotDeclaration],
        passages: Iterable[PassageDeclaration],
        objects: Iterable[ObjectDeclaration],
        item_specs: Iterable[ItemSpecDeclaration],
        groupings: Iterable[GroupingDeclaration],
        groups: Iterable[GroupDeclaration],
        characters: Iterable[CharacterDeclaration],
        world_stages: Iterable[WorldStageDeclaration],
        group_decisions: Iterable[GroupDecisionDeclaration],
        sections: Iterable[SpotSectionDeclaration],
        outcomes: Iterable[OutcomeDeclaration],
        monster_specs: Iterable[MonsterSpecDeclaration] = (),
        monster_spawns: Iterable[MonsterSpawnDeclaration] = (),
        status_effects: Iterable[StatusEffectDeclaration] = (),
    ) -> None:
        self._flags = _DeclaredOfKind("flag", "flag_id", flags)
        self._spots = _DeclaredOfKind("spot", "spot_id", spots)
        self._passages = _DeclaredOfKind("passage", "passage_id", passages)
        self._objects = _DeclaredOfKind("object", "object_id", objects)
        self._item_specs = _DeclaredOfKind("item_spec", "item_spec_id", item_specs)
        self._groupings = _DeclaredOfKind("grouping", "grouping_id", groupings)
        self._groups = _DeclaredOfKind("group", "group_id", groups)
        self._characters = _DeclaredOfKind("character", "person_id", characters)
        self._world_stages = _DeclaredOfKind("world_stage", "stage_id", world_stages)
        self._group_decisions = _DeclaredOfKind("group_decision", "decision_id", group_decisions)
        self._sections = _DeclaredOfKind("section", "section_id", sections)
        self._outcomes = _DeclaredOfKind("outcome", "outcome_id", outcomes)
        self._monster_specs = _DeclaredOfKind("monster_kind", "monster_spec_id", monster_specs)
        self._monster_spawns = _DeclaredOfKind("monster_spawn", "spawn_id", monster_spawns)
        self._status_effects = _DeclaredOfKind("status_effect", "status_effect_type", status_effects)
        flaws = [
            *self._duplicated_name_flaws(),
            *self._passage_flaws(),
            *self._object_flaws(),
            *self._spots_named_alike_flaws(),
            *self._section_flaws(),
            *self._group_flaws(),
            *self._character_flaws(),
            *self._monster_spec_flaws(),
            *self._monster_spawn_flaws(),
            *self._status_effects_named_alike_flaws(),
        ]
        if flaws:
            raise WorldDesignFlawsException(flaws)

    def flag(self, name: str, at: DesignLocation) -> FlagDeclaration:
        return self._flags.get(name, at)

    def spot(self, name: str, at: DesignLocation) -> SpotDeclaration:
        return self._spots.get(name, at)

    def spot_of(self, spot_id: SpotId) -> SpotDeclaration:
        return self._spots.with_id(spot_id)

    def spot_flaws_if_unknown(self, spot_id: SpotId, at: DesignLocation) -> list[DesignFlaw]:
        return self._spots.flaws_if_unknown(spot_id.value, at)

    def require_declared_spot(self, spot_id: SpotId) -> None:
        self._spots.require(spot_id)

    def passage(self, name: str, at: DesignLocation) -> PassageDeclaration:
        return self._passages.get(name, at)

    def passage_of(self, passage_id: PassageId) -> PassageDeclaration:
        return self._passages.with_id(passage_id)

    def require_declared_passage(self, passage_id: PassageId) -> None:
        self._passages.require(passage_id)

    def object(self, name: str, at: DesignLocation) -> ObjectDeclaration:
        return self._objects.get(name, at)

    def object_of(self, object_id: ObjectId) -> ObjectDeclaration:
        return self._objects.with_id(object_id)

    def object_flaws_if_unknown(self, object_id: ObjectId, at: DesignLocation) -> list[DesignFlaw]:
        return self._objects.flaws_if_unknown(object_id.value, at)

    def object_state_key(self, object_name: str, key: str, at: DesignLocation) -> ObjectStateKeyDeclaration:
        obj = self._objects.get(object_name, at)
        for state_key in obj.state_keys:
            if state_key.key.value == key:
                return state_key
        raise UnknownNameFlaw(DesignFlaw(at, f"object {object_name!r} has no state key {key!r}"))

    def item_spec(self, name: str, at: DesignLocation) -> ItemSpecDeclaration:
        return self._item_specs.get(name, at)

    def item_spec_of(self, item_spec_id: ItemSpecId) -> ItemSpecDeclaration:
        return self._item_specs.with_id(item_spec_id)

    def group(self, name: str, at: DesignLocation) -> GroupDeclaration:
        return self._groups.get(name, at)

    def group_of(self, group_id: GroupId) -> GroupDeclaration:
        return self._groups.with_id(group_id)

    def character(self, name: str, at: DesignLocation) -> CharacterDeclaration:
        return self._characters.get(name, at)

    def character_of(self, person: PersonId) -> CharacterDeclaration:
        return self._characters.with_id(person)

    def require_declared_character(self, person: PersonId) -> None:
        self._characters.require(person)

    def all_characters(self) -> tuple[CharacterDeclaration, ...]:
        return tuple(self._characters)

    def world_stage(self, name: str, at: DesignLocation) -> WorldStageDeclaration:
        return self._world_stages.get(name, at)

    def world_stage_of(self, stage_id: WorldStageId) -> WorldStageDeclaration:
        return self._world_stages.with_id(stage_id)

    def group_decision(self, name: str, at: DesignLocation) -> GroupDecisionDeclaration:
        return self._group_decisions.get(name, at)

    def group_decision_of(self, decision_id: GroupDecisionId) -> GroupDecisionDeclaration:
        return self._group_decisions.with_id(decision_id)

    def section(self, name: str, at: DesignLocation) -> SpotSectionDeclaration:
        return self._sections.get(name, at)

    def section_of(self, section_id: SpotSectionId) -> SpotSectionDeclaration:
        return self._sections.with_id(section_id)

    def sections_at(self, spot: SpotId) -> tuple[SpotSectionDeclaration, ...]:
        return tuple(section for section in self._sections if section.spot_id == spot)

    def all_flags(self) -> tuple[FlagDeclaration, ...]:
        return tuple(self._flags)

    def all_spots(self) -> tuple[SpotDeclaration, ...]:
        return tuple(self._spots)

    def first_passage_between(self, start: SpotId, end: SpotId) -> PassageDeclaration:
        # 同じ相手へ道が何本あっても、どれを通るかは目撃の文を作るときに分からないので、宣言の順で最初のものを名前に使う
        for passage in self.all_passages():
            if passage.far_end_from(start) == end:
                return passage
        raise UndeclaredNounException(f"no passage leads from {start.value} to {end.value}")

    def all_passages(self) -> tuple[PassageDeclaration, ...]:
        return tuple(self._passages)

    def all_objects(self) -> tuple[ObjectDeclaration, ...]:
        return tuple(self._objects)

    def starting_people(self, default_hp: HitPoints, default_pack_capacity: Capacity) -> tuple[StartingPerson, ...]:
        return tuple(
            StartingPerson(
                person=character.person_id,
                spawn_spot=self._spots.with_id(character.spawn_spot),
                items=tuple(self._item_specs.with_id(item) for item in character.initial_items),
                held=tuple(self._item_specs.with_id(item) for item in character.initial_held),
                groups=tuple(self._groups.with_id(group) for group in character.initial_groups),
                knows=character.knows_at_start,
                hp=character.starting_hp(default_hp),
                pack_capacity=character.starting_pack_capacity(default_pack_capacity),
            )
            for character in self._characters
        )

    def all_sections(self) -> tuple[SpotSectionDeclaration, ...]:
        return tuple(self._sections)

    def all_group_decisions(self) -> tuple[GroupDecisionDeclaration, ...]:
        return tuple(self._group_decisions)

    def all_world_stages(self) -> tuple[WorldStageDeclaration, ...]:
        return tuple(self._world_stages)

    def all_outcomes(self) -> tuple[OutcomeDeclaration, ...]:
        return tuple(self._outcomes)

    def outcome(self, name: str, at: DesignLocation) -> OutcomeDeclaration:
        return self._outcomes.get(name, at)

    def outcome_of(self, outcome_id: OutcomeId) -> OutcomeDeclaration:
        return self._outcomes.with_id(outcome_id)

    def monster_spec_of(self, spec_id: MonsterSpecId) -> MonsterSpecDeclaration:
        return self._monster_specs.with_id(spec_id)

    def monster_spawn(self, name: str, at: DesignLocation) -> MonsterSpawnDeclaration:
        return self._monster_spawns.get(name, at)

    def monster_spawn_of(self, spawn_id: MonsterSpawnId) -> MonsterSpawnDeclaration:
        return self._monster_spawns.with_id(spawn_id)

    def all_monster_spawns(self) -> tuple[MonsterSpawnDeclaration, ...]:
        return tuple(self._monster_spawns)

    def monster_called(self, spec_id: MonsterSpecId, number: MonsterNumber) -> DisplayName:
        # 居合わせた数でなく世界の数で決める。場所によって同じモンスターの呼び名が変わらないように (D2420)
        name = self.monster_spec_of(spec_id).name
        same_kind = sum(spawn.count.value for spawn in self._monster_spawns if spawn.spec == spec_id)
        return name if same_kind == 1 else DisplayName(f"{name.text} ({number.value})")

    def status_effect(self, name: str, at: DesignLocation) -> StatusEffectDeclaration:
        return self._status_effects.get(name, at)

    def status_effect_of(self, status_effect_type: StatusEffectType) -> StatusEffectDeclaration:
        return self._status_effects.with_id(status_effect_type)

    def require_declared_status_effect(self, status_effect_type: StatusEffectType) -> None:
        self._status_effects.require(status_effect_type)

    def _duplicated_name_flaws(self) -> list[DesignFlaw]:
        kinds: tuple[_DeclaredOfKind[Any], ...] = (
            self._flags,
            self._spots,
            self._passages,
            self._objects,
            self._item_specs,
            self._groupings,
            self._groups,
            self._characters,
            self._world_stages,
            self._group_decisions,
            self._sections,
            self._outcomes,
            self._monster_specs,
            self._monster_spawns,
            self._status_effects,
        )
        return [flaw for kind in kinds for flaw in kind.duplicated_name_flaws()]

    def _passage_flaws(self) -> list[DesignFlaw]:
        return [
            flaw
            for passage in self._passages
            for index, end in enumerate(passage.ends)
            for flaw in self._spots.flaws_if_unknown(end.value, self._passages.location(passage, f"ends[{index}]"))
        ]

    def _object_flaws(self) -> list[DesignFlaw]:
        unknown_spots = [
            flaw
            for obj in self._objects
            for flaw in self._spots.flaws_if_unknown(obj.spot_id.value, self._objects.location(obj, "spot_id"))
        ]
        return unknown_spots + self._objects_named_alike_flaws()

    def _spots_named_alike_flaws(self) -> list[DesignFlaw]:
        # 行き先は名前で選ぶので、世界の中で場所の名前が重なると見分けられない (D2226)。
        first_named: dict[str, SpotId] = {}
        return [
            DesignFlaw(
                self._spots.location(spot, "name"),
                f"spot {spot.name.text!r} is named the same as spot {first_named[spot.name.text].value!r}",
            )
            for spot in self._spots
            if first_named.setdefault(spot.name.text, spot.spot_id) != spot.spot_id
        ]

    def _objects_named_alike_flaws(self) -> list[DesignFlaw]:
        # 行動の選択肢では物を名前で選ぶので、同じ場所で名前が重なると見分けられない (D2226)。
        first_named: dict[tuple[SpotId, str], ObjectId] = {}
        flaws: list[DesignFlaw] = []
        for obj in self._objects:
            key = (obj.spot_id, obj.name.text)
            if first_named.setdefault(key, obj.object_id) != obj.object_id:
                flaws.append(
                    DesignFlaw(
                        self._objects.location(obj, "name"),
                        f"object {obj.name.text!r} is named the same as another object in spot {obj.spot_id.value!r}",
                    )
                )
        return flaws

    def _section_flaws(self) -> list[DesignFlaw]:
        flaws: list[DesignFlaw] = []
        for section in self._sections:
            flaws += self._spots.flaws_if_unknown(section.spot_id.value, self._sections.location(section, "spot_id"))
            for index, object_id in enumerate(section.reachable_objects):
                at = self._sections.location(section, f"reachable_objects[{index}]")
                obj = self._objects.find(object_id.value)
                if obj is None:
                    flaws += self._objects.flaws_if_unknown(object_id.value, at)
                elif obj.spot_id != section.spot_id:
                    flaws.append(
                        DesignFlaw(
                            at,
                            f"object {object_id.value!r} is at spot {obj.spot_id.value!r}, "
                            f"not {section.spot_id.value!r}",
                        )
                    )
        return flaws

    def _group_flaws(self) -> list[DesignFlaw]:
        flaws: list[DesignFlaw] = []
        for group in self._groups:
            at = self._groups.location(group, "grouping")
            name = group.grouping.grouping_id.value
            declared = self._groupings.find(name)
            if declared is None:
                flaws += self._groupings.flaws_if_unknown(name, at)
            elif declared != group.grouping:
                flaws.append(DesignFlaw(at, f"grouping {name!r} differs from its declaration"))
        return flaws

    def _character_flaws(self) -> list[DesignFlaw]:
        flaws: list[DesignFlaw] = []
        for character in self._characters:
            flaws += self._spots.flaws_if_unknown(
                character.spawn_spot.value, self._characters.location(character, "spawn_spot")
            )
            for index, item in enumerate(character.initial_items):
                flaws += self._item_specs.flaws_if_unknown(
                    item.value, self._characters.location(character, f"initial_items[{index}]")
                )
            flaws += self._held_at_start_flaws(character)
            flaws += self._initial_group_flaws(character)
            for index, person in enumerate(character.knows_at_start):
                flaws += self._characters.flaws_if_unknown(
                    person.value, self._characters.location(character, f"knows_at_start[{index}]")
                )
        return flaws

    def _held_at_start_flaws(self, character: CharacterDeclaration) -> list[DesignFlaw]:
        hands_in_use = HandsInUse(0)
        for index, item in enumerate(character.initial_held):
            spec = self._item_specs.find(item.value)
            if spec is None:
                continue
            hands_in_use = hands_in_use.with_also(spec.hands_needed)
            if hands_in_use.exceeds_hands_of_a_person():
                return [
                    DesignFlaw(
                        self._characters.location(character, f"initial_held[{index}]"),
                        f"holding item_spec {item.value!r} at start needs {hands_in_use.value} hands, "
                        f"but a person has {HANDS_OF_A_PERSON}",
                    )
                ]
        return []

    def _initial_group_flaws(self, character: CharacterDeclaration) -> list[DesignFlaw]:
        flaws: list[DesignFlaw] = []
        joined: dict[GroupingId, GroupDeclaration] = {}
        for index, group_id in enumerate(character.initial_groups):
            at = self._characters.location(character, f"initial_groups[{index}]")
            group = self._groups.find(group_id.value)
            if group is None:
                flaws += self._groups.flaws_if_unknown(group_id.value, at)
                continue
            grouping_id = group.grouping.grouping_id
            if grouping_id in joined:
                flaws.append(
                    DesignFlaw(
                        at,
                        f"group {group_id.value!r} and group {joined[grouping_id].group_id.value!r} "
                        f"both belong to grouping {grouping_id.value!r}",
                    )
                )
                continue
            joined[grouping_id] = group
        return flaws

    def _monster_spec_flaws(self) -> list[DesignFlaw]:
        unknown_drops = [
            flaw
            for spec in self._monster_specs
            for index, drop in enumerate(spec.drops)
            for flaw in self._item_specs.flaws_if_unknown(
                drop.item_spec.value, self._monster_specs.location(spec, f"drops[{index}].item_spec")
            )
        ]
        unknown_status_effects = [
            flaw
            for spec in self._monster_specs
            if isinstance(spec.attack.status_effect, StatusEffectFromAttack)
            for flaw in self._status_effects.flaws_if_unknown(
                spec.attack.status_effect.status_effect.value,
                self._monster_specs.location(spec, "attack.add_status_effect.status_effect"),
            )
        ]
        return unknown_drops + unknown_status_effects + self._monster_specs_named_alike_flaws()

    def _monster_specs_named_alike_flaws(self) -> list[DesignFlaw]:
        # 番号は種類ごとに数えるので、呼び名の重なる種類が居合わせると同じ呼び名が並び、選び分けられない (D2420)
        first_named: dict[str, MonsterSpecId] = {}
        return [
            DesignFlaw(
                self._monster_specs.location(spec, "name"),
                f"monster kind {spec.name.text!r} is named the same as {first_named[spec.name.text].value!r}",
            )
            for spec in self._monster_specs
            if first_named.setdefault(spec.name.text, spec.monster_spec_id) != spec.monster_spec_id
        ]

    def _status_effects_named_alike_flaws(self) -> list[DesignFlaw]:
        # 本人は身体の状態の行の名前で見分けるので、重なると、どの手当てが要るかが分からない
        first_named: dict[str, StatusEffectType] = {}
        return [
            DesignFlaw(
                self._status_effects.location(effect, "name"),
                f"status_effect {effect.name.text!r} is named the same as {first_named[effect.name.text].value!r}",
            )
            for effect in self._status_effects
            if first_named.setdefault(effect.name.text, effect.status_effect_type) != effect.status_effect_type
        ]

    def _monster_spawn_flaws(self) -> list[DesignFlaw]:
        flaws: list[DesignFlaw] = []
        for spawn in self._monster_spawns:
            flaws += self._monster_specs.flaws_if_unknown(
                spawn.spec.value, self._monster_spawns.location(spawn, "kind")
            )
            flaws += spawn.territory_flaws(partial(self._monster_spawns.location, spawn))
            for index, spot in enumerate(spawn.territory):
                flaws += self._spots.flaws_if_unknown(
                    spot.value, self._monster_spawns.location(spawn, f"territory[{index}]")
                )
        return flaws
