from __future__ import annotations

import re
from collections.abc import Iterable
from typing import final

from ai_rpg_world.game_world.domain.people.names_known_by_person import PersonLearnedNameEvent
from ai_rpg_world.game_world.domain.value_object import PersonId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario
from ai_rpg_world.play_session.infrastructure.roles_from_scenario import roles_from_scenario

_HEARD_WORDS = re.compile(r"「[^」]*」|『[^』]*』")
_KATAKANA = "ァ-ヶー"


def _as_a_whole_word(name: str) -> re.Pattern[str]:
    # カタカナの名前は、別の語の一部にもなる (「シナリオ」の中の「リオ」)
    before = rf"(?<![{_KATAKANA}])" if re.match(f"[{_KATAKANA}]", name) else ""
    after = rf"(?![{_KATAKANA}])" if re.search(f"[{_KATAKANA}]$", name) else ""
    return re.compile(before + re.escape(name) + after)


@final
class StrangerNamesWatched:
    """画面に名前を出すかを決めるコードを使わない。使うと、そこが壊れたときに漏れも見えなくなる。"""

    def __init__(self, scenario: LoadedScenario) -> None:
        self._names = {role.person: _as_a_whole_word(role.being_name) for role in roles_from_scenario(scenario)}
        self._appearances = {
            character.person_id: character.appearance.text for character in scenario.design.nouns.all_characters()
        }
        self._knows = {person.person: set(person.knows) for person in scenario.design.initial_world().people}
        self.turns_seeing_strangers = 0

    def receive(self, events: Iterable[object]) -> None:
        for event in events:
            if isinstance(event, PersonLearnedNameEvent):
                self._knows[event.knower].add(event.known)

    def lines_naming_strangers(self, reader: PersonId, texts: Iterable[str]) -> list[str]:
        strangers = self._names.keys() - self._knows[reader] - {reader}
        lines = [line for text in texts for line in text.splitlines()]
        if any(self._appearances[stranger] in line for stranger in strangers for line in lines):
            self.turns_seeing_strangers += 1
        return [
            line.strip()
            for line in lines
            if any(self._names[stranger].search(_HEARD_WORDS.sub("", line)) for stranger in strangers)
        ]
