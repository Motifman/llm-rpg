from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from string import Formatter
from typing import final

from ai_rpg_world.game_world.domain.action.built_in_attempts import IntroductionAttempt, SpeechAttempt
from ai_rpg_world.game_world.domain.action.introduction_words import IntroductionWords
from ai_rpg_world.game_world.domain.action.speech import SpeechContent
from ai_rpg_world.game_world.domain.condition.text_with_world_values import TextWithWorldValues
from ai_rpg_world.game_world.domain.condition.world_value_reads import ObjectValue
from ai_rpg_world.game_world.domain.objects_and_items.object_state import TextWrittenEvent
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.people.names_known_by_person import PersonLearnedNameEvent
from ai_rpg_world.game_world.domain.value_object import PersonId
from ai_rpg_world.game_world.domain.world_records.latest_actions import PersonActedEvent
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario
from ai_rpg_world.play_session.infrastructure.roles_from_scenario import roles_from_scenario

_KATAKANA = "ァ-ヶー"


def _as_a_whole_word(name: str) -> re.Pattern[str]:
    # カタカナの名前は、別の語の一部にもなる (「シナリオ」の中の「リオ」)
    before = rf"(?<![{_KATAKANA}])" if re.match(f"[{_KATAKANA}]", name) else ""
    after = rf"(?![{_KATAKANA}])" if re.search(f"[{_KATAKANA}]$", name) else ""
    return re.compile(before + re.escape(name) + after)


_Surroundings = frozenset[tuple[str, str]]


def _surroundings(text: TextWithUnassignedPeople, placeholder: str) -> Iterator[tuple[str, str]]:
    parts = [(literal, name) for literal, name, _, _ in Formatter().parse(text.template)]
    for (before, name), (after, _) in zip(parts, [*parts[1:], ("", None)]):
        # 前後に決まった文字の無い文は、名前だけが出た行と見分けられない
        if name == placeholder and before + after:
            yield before, after


def _declared_in(node: object, seen: set[int]) -> Iterator[object]:
    """宣言の中の値をすべてたどる。文の種類を並べて選ぶと、足した文を見落とす。"""
    if id(node) in seen:
        return
    seen.add(id(node))
    yield node
    if isinstance(node, Mapping):
        children = [*node.keys(), *node.values()]
    elif isinstance(node, (tuple, list, set, frozenset)):
        children = list(node)
    else:
        children = list(getattr(node, "__dict__", {}).values())
    for child in children:
        yield from _declared_in(child, seen)


def _spoken_words(event: PersonActedEvent) -> str | None:
    match event.attempt:
        case SpeechAttempt(content=SpeechContent(text=words)):
            return words
        case IntroductionAttempt(words=IntroductionWords(content=SpeechContent(text=words))):
            return words
    return None


@final
class StrangerNamesWatched:
    """画面に名前を出すかを決めるコードを使わない。使うと、そこが壊れたときに漏れも見えなくなる。"""

    def __init__(self, scenario: LoadedScenario) -> None:
        self._names = {role.person: _as_a_whole_word(role.being_name) for role in roles_from_scenario(scenario)}
        self._appearances = {
            character.person_id: character.appearance.text for character in scenario.design.nouns.all_characters()
        }
        self._knows = {person.person: set(person.knows) for person in scenario.design.initial_world().people}
        declared = list(_declared_in(scenario.design, set()))
        self._around_speech: _Surroundings = frozenset(
            around
            for text in declared
            if isinstance(text, TextWithUnassignedPeople)
            for around in _surroundings(text, "speech")
        )
        self._around_written: _Surroundings = frozenset(
            around
            for text in declared
            if isinstance(text, TextWithWorldValues)
            for placeholder, read in text.reads.items()
            if isinstance(read, ObjectValue)
            for around in _surroundings(text.text, placeholder)
        )
        self._spoken_or_written: set[str] = set()
        self.wears_name_tags = scenario.design.world_rules.name_tags
        self.turns_seeing_strangers = 0

    def receive(self, events: Iterable[object]) -> None:
        for event in events:
            if isinstance(event, PersonLearnedNameEvent):
                self._knows[event.knower].add(event.known)
            elif isinstance(event, PersonActedEvent) and (words := _spoken_words(event)) is not None:
                self._allow(words, self._around_speech)
            elif isinstance(event, TextWrittenEvent):
                self._allow(event.after.body.value, self._around_written)

    def lines_naming_strangers(self, reader: PersonId, texts: Iterable[str]) -> list[str]:
        if self.wears_name_tags:
            return []
        strangers = self._names.keys() - self._knows[reader] - {reader}
        shown = "\n".join(texts)
        naming = [
            line.strip()
            for line, told_by_world in zip(shown.split("\n"), self._without_spoken_or_written(shown).split("\n"))
            if any(self._names[stranger].search(told_by_world) for stranger in strangers)
        ]
        if naming or any(self._appearances[stranger] in shown for stranger in strangers):
            self.turns_seeing_strangers += 1
        return naming

    def _allow(self, words: str, surroundings: _Surroundings) -> None:
        if any(name.search(words) for name in self._names.values()):
            self._spoken_or_written |= {before + words + after for before, after in surroundings}

    def _without_spoken_or_written(self, shown: str) -> str:
        for passage in sorted(self._spoken_or_written, key=len, reverse=True):
            shown = shown.replace(passage, "\n" * passage.count("\n"))
        return shown
