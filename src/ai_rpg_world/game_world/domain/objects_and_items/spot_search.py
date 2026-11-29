from __future__ import annotations

from dataclasses import dataclass
from functools import reduce
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.action.trigger import SpotSearchInProgress
from ai_rpg_world.game_world.domain.condition.failure_texts import people_in_text
from ai_rpg_world.game_world.domain.exception.action_exception import SpotSearchNotSettledException
from ai_rpg_world.game_world.domain.value_object import Count, PersonId, SpotId

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.action.trigger import Trigger
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.declaration.search_texts import SearchTexts
    from ai_rpg_world.game_world.domain.declaration.verb.discoverable_declaration import DiscoverableDeclaration
    from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates
    from ai_rpg_world.game_world.domain.people import TextAboutPeople


@final
@dataclass(frozen=True)
class SearchFindings:
    spot: SpotId
    searcher: PersonId
    count: Count
    found: tuple[DiscoverableDeclaration, ...]

    def found_nothing(self) -> bool:
        return not self.found

    def noticed_with(self, texts: SearchTexts, trigger: Trigger) -> TextAboutPeople:
        if self.found_nothing():
            return texts.nothing_found_noticed()
        first, *rest = (people_in_text(discoverable.found_text, trigger) for discoverable in self.found)
        return reduce(lambda joined, text: joined.followed_by(text), rest, first)


@final
@dataclass(frozen=True)
class SearchNotSettled:
    def noticed_with(self, texts: SearchTexts, trigger: Trigger) -> TextAboutPeople:
        raise SpotSearchNotSettledException("what the searcher noticed is asked before what is found is settled")


@final
class SpotSearch:
    def __init__(self, spot: SpotId, discoverables_here: tuple[DiscoverableDeclaration, ...]) -> None:
        self._spot = spot
        self._discoverables_here = discoverables_here

    def findings_for(self, searcher: PersonId, facts: WorldFacts, trigger: Trigger) -> SearchFindings:
        progress = facts.search_progress(self._spot)
        count = progress.search_count(searcher) + Count(1)
        searching = SpotSearchInProgress(outer=trigger, spot=self._spot, searcher=searcher, count=count)
        # 見つける判定を先に全部済ませる。見つけた物の効果で、ほかの物の見つかり方が変わらないように
        found = tuple(
            discoverable
            for discoverable in self._discoverables_here
            if not progress.is_found(discoverable, searcher) and discoverable.condition.holds(facts, searching)
        )
        return SearchFindings(spot=self._spot, searcher=searcher, count=count, found=found)

    def carry_out(self, findings: SearchFindings, facts: WorldFacts, world: WorldAggregates, trigger: Trigger) -> None:
        progress = world.search_progress(self._spot)
        progress.record_search(findings.searcher)
        if findings.found_nothing():
            progress.record_found_nothing(findings.searcher)
        for discoverable in findings.found:
            progress.mark_found(discoverable, findings.searcher)
            discoverable.when_found.apply(facts, world, trigger)
