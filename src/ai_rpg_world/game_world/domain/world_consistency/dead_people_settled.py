from __future__ import annotations

from collections.abc import Iterator
from typing import final

from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.exception.world_consistency_exception import WorldInconsistentException
from ai_rpg_world.game_world.domain.value_object import PersonId
from ai_rpg_world.game_world.domain.whereabouts.occupant import DepartedPerson


@final
class DeadPeopleSettled:
    """死んだ人について、世界のほかの部分が同じ確定の中で追いついているかを確かめる。

    死を確定してから、結末・居場所・投票をあとのハンドラで追いつかせると、その間に読む処理が食い違った世界を見る (#2532)。
    """

    @staticmethod
    def require(facts: WorldFacts) -> None:
        gaps = tuple(DeadPeopleSettled._gaps(facts))
        if gaps:
            raise WorldInconsistentException("; ".join(gaps))

    @staticmethod
    def _gaps(facts: WorldFacts) -> Iterator[str]:
        departed_persons_act = facts.rules().departed_persons_act
        for person in facts.people():
            if not facts.vitals(person).is_dead():
                continue
            yield from DeadPeopleSettled._gaps_of(facts, person, departed_persons_act)

    @staticmethod
    def _gaps_of(facts: WorldFacts, person: PersonId, departed_persons_act: bool) -> Iterator[str]:
        if facts.outcomes().is_undecided(person):
            yield f"{person.value} is dead but has no outcome"
        if departed_persons_act and not facts.whereabouts().has_placed(DepartedPerson(person)):
            yield f"{person.value} is dead but is not placed as a departed person"
        for declaration in facts.nouns().all_group_decisions():
            if facts.group_decision(declaration).involves(person):
                yield f"{person.value} is dead but is still in the open {declaration.decision_id.value}"
