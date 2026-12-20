from __future__ import annotations

from dataclasses import dataclass, replace
from typing import final

from ai_rpg_world.game_world.domain.condition.requirements import Requirements
from ai_rpg_world.game_world.domain.condition.subject import SubjectKind
from ai_rpg_world.game_world.domain.design_flaw import DesignFlaw, DesignLocation
from ai_rpg_world.game_world.domain.value_object.argument_name import ArgumentName

_IN_ACTION = frozenset({SubjectKind.ACTOR, SubjectKind.NAMED_PERSON})


@final
@dataclass(frozen=True)
class RulePlacement:
    location: DesignLocation
    subjects: frozenset[SubjectKind]
    arguments: frozenset[ArgumentName]
    allows_chance: bool
    knows_who_took_part_in_joint_action: bool = False

    @classmethod
    def in_action(cls, location: DesignLocation, arguments: frozenset[ArgumentName]) -> RulePlacement:
        return cls(location=location, subjects=_IN_ACTION, arguments=arguments, allows_chance=True)

    @classmethod
    def in_person_interaction(cls, location: DesignLocation, arguments: frozenset[ArgumentName]) -> RulePlacement:
        return cls(
            location=location, subjects=_IN_ACTION | {SubjectKind.TARGET}, arguments=arguments, allows_chance=True
        )

    @classmethod
    def in_group_decision_result(cls, location: DesignLocation) -> RulePlacement:
        return cls(
            location=location,
            subjects=frozenset({SubjectKind.CHOSEN_BY_GROUP, SubjectKind.NAMED_PERSON}),
            arguments=frozenset(),
            allows_chance=True,
        )

    @classmethod
    def in_world(cls, location: DesignLocation) -> RulePlacement:
        return cls(
            location=location,
            subjects=frozenset({SubjectKind.NAMED_PERSON}),
            arguments=frozenset(),
            allows_chance=True,
        )

    @classmethod
    def in_object_look(cls, location: DesignLocation) -> RulePlacement:
        # 人によって、また見渡すたびに変わる見え方にしないため、世界の状態だけで決まる条件に限る (#2067)
        return cls(
            location=location,
            subjects=frozenset({SubjectKind.NAMED_PERSON}),
            arguments=frozenset(),
            allows_chance=False,
        )

    @classmethod
    def in_distant_view(cls, location: DesignLocation) -> RulePlacement:
        # 遠景は場所の景色なので、物の見え方と同じく、見る人によらず世界の状態だけで決まる条件に限る
        return cls.in_object_look(location)

    @classmethod
    def in_monster_presence(cls, location: DesignLocation) -> RulePlacement:
        # モンスターがいるかどうかは、誰かの行為によらず世界の状態だけで決まる条件に限る
        return cls.in_object_look(location)

    @classmethod
    def in_joint_action_settlement(cls, location: DesignLocation) -> RulePlacement:
        return replace(cls.in_world(location), knows_who_took_part_in_joint_action=True)

    def at_field(self, field: str) -> RulePlacement:
        return replace(self, location=replace(self.location, field=field))

    def flaws_of(self, requirements: Requirements) -> list[DesignFlaw]:
        unusable_subjects = sorted(kind.name for kind in requirements.subjects - self.subjects)
        undeclared_arguments = sorted(
            argument.value for argument in requirements.uses_action_arguments - self.arguments
        )
        flaws: list[DesignFlaw] = []
        if unusable_subjects:
            flaws.append(DesignFlaw(self.location, f"cannot refer to {unusable_subjects} here"))
        if requirements.uses_chance and not self.allows_chance:
            flaws.append(DesignFlaw(self.location, "cannot use chance here"))
        if requirements.reads_who_took_part_in_joint_action and not self.knows_who_took_part_in_joint_action:
            flaws.append(DesignFlaw(self.location, "cannot ask who took part in a joint action here"))
        if undeclared_arguments:
            flaws.append(
                DesignFlaw(self.location, f"reads arguments {undeclared_arguments} the action does not declare")
            )
        return flaws
