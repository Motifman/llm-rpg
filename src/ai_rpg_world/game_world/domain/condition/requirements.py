from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.declaration.progress import FlagDeclaration, GroupDecisionDeclaration
from ai_rpg_world.game_world.domain.declaration.time_and_weather.day_phase_name import DayPhaseName
from ai_rpg_world.game_world.domain.value_object.argument_name import ArgumentName
from ai_rpg_world.game_world.domain.value_object.happening_id import HappeningId

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.subject import SubjectKind


@final
@dataclass(frozen=True)
class Requirements:
    subjects: frozenset[SubjectKind]
    uses_chance: bool
    uses_action_arguments: frozenset[ArgumentName]
    waits_for_flags: frozenset[FlagDeclaration]
    reads_world_stage: bool
    reads_day_phases: frozenset[DayPhaseName]
    reads_weather: bool
    raises_flags: frozenset[FlagDeclaration]
    closes_group_decisions: frozenset[GroupDecisionDeclaration]
    may_hide_membership: bool
    reads_happenings: frozenset[HappeningId]
    reads_world_tick: bool = False
    reads_who_took_part_in_joint_action: bool = False
    uses_hunger: bool = False

    @classmethod
    def nothing(cls) -> Requirements:
        return cls(
            subjects=frozenset(),
            uses_chance=False,
            uses_action_arguments=frozenset(),
            waits_for_flags=frozenset(),
            reads_world_stage=False,
            reads_day_phases=frozenset(),
            reads_weather=False,
            raises_flags=frozenset(),
            closes_group_decisions=frozenset(),
            may_hide_membership=False,
            reads_happenings=frozenset(),
        )

    def combined_with(self, other: Requirements) -> Requirements:
        return Requirements(
            subjects=self.subjects | other.subjects,
            uses_chance=self.uses_chance or other.uses_chance,
            uses_action_arguments=self.uses_action_arguments | other.uses_action_arguments,
            waits_for_flags=self.waits_for_flags | other.waits_for_flags,
            reads_world_stage=self.reads_world_stage or other.reads_world_stage,
            reads_day_phases=self.reads_day_phases | other.reads_day_phases,
            reads_weather=self.reads_weather or other.reads_weather,
            raises_flags=self.raises_flags | other.raises_flags,
            closes_group_decisions=self.closes_group_decisions | other.closes_group_decisions,
            may_hide_membership=self.may_hide_membership or other.may_hide_membership,
            reads_happenings=self.reads_happenings | other.reads_happenings,
            reads_world_tick=self.reads_world_tick or other.reads_world_tick,
            reads_who_took_part_in_joint_action=(
                self.reads_who_took_part_in_joint_action or other.reads_who_took_part_in_joint_action
            ),
            uses_hunger=self.uses_hunger or other.uses_hunger,
        )

    def without_subject(self, kind: SubjectKind) -> Requirements:
        return replace(self, subjects=self.subjects - {kind})
