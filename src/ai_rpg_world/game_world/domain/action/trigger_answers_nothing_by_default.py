from __future__ import annotations

from typing import TYPE_CHECKING

from ai_rpg_world.game_world.domain.action.action_arguments import TextArgumentValue
from ai_rpg_world.game_world.domain.condition.subject import SubjectKind
from ai_rpg_world.game_world.domain.exception.trigger_exception import (
    ArgumentNotInTriggerException,
    ItemNotInTriggerException,
    JointActionNotInTriggerException,
    SubjectNotInTriggerException,
)
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.value_object import Count, PersonId, SpotId
from ai_rpg_world.game_world.domain.value_object.argument_name import ArgumentName

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts


class TriggerAnswersNothingByDefault:
    def person_as(self, kind: SubjectKind) -> PersonId:
        raise SubjectNotInTriggerException(f"{self!r} does not answer {kind.name}")

    def this_item(self) -> ItemInstanceId:
        raise ItemNotInTriggerException(f"{self!r} does not answer the item")

    def argument(self, name: ArgumentName) -> TextArgumentValue | ItemInstanceId:
        raise ArgumentNotInTriggerException(f"{self!r} does not answer the argument {name.value!r}")

    def search_count_of(self, person: PersonId, spot: SpotId, facts: WorldFacts) -> Count:
        return facts.search_progress(spot).search_count(person)

    def took_part_in_joint_action(self, person: PersonId) -> bool:
        raise JointActionNotInTriggerException(f"{self!r} does not answer who took part in a joint action")
