from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import final

from ai_rpg_world.game_world.domain.value_object import PersonId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario
from ai_rpg_world.play_session.infrastructure.roles_from_scenario import roles_from_scenario


@final
class PrivateBriefingsWatched:
    """シナリオが一部の人だけに渡す文 (known_facts と objective) が、渡していない人への文に出ないことを見る。"""

    def __init__(self, scenario: LoadedScenario) -> None:
        told = {
            role.person: f"{role.known_facts.text}\n{role.objective or ''}" for role in roles_from_scenario(scenario)
        }
        self._private_from: Mapping[PersonId, frozenset[str]] = {
            reader: frozenset(
                sentence
                for person, text in told.items()
                if person != reader
                for sentence in _sentences(text)
                if sentence not in own
            )
            for reader, own in told.items()
        }

    @property
    def watches_nothing(self) -> bool:
        return not any(self._private_from.values())

    def shown_to(self, reader: PersonId, texts: Iterable[str]) -> list[str]:
        shown = "\n".join(texts)
        return sorted(sentence for sentence in self._private_from[reader] if sentence in shown)


def _sentences(text: str) -> list[str]:
    return [sentence.strip() for sentence in re.split(r"[。\n]", text) if sentence.strip()]
