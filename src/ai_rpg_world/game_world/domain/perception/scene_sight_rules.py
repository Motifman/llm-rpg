from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import final

from ai_rpg_world.game_world.domain.lighting import SeesClearly, SeesNothing, SeesShapes, SightQuality


@final
@dataclass(frozen=True)
class SceneSightRule:
    shows_description: bool
    shows_distant_views_unseen_in_dark: bool
    shows_people: bool
    identifies_people: bool
    shows_items: bool
    shows_objects_unseen_in_dark: bool


_RULES: Mapping[SightQuality, SceneSightRule] = MappingProxyType(
    {
        SeesClearly(): SceneSightRule(
            shows_description=True,
            shows_distant_views_unseen_in_dark=True,
            shows_people=True,
            identifies_people=True,
            shows_items=True,
            shows_objects_unseen_in_dark=True,
        ),
        SeesShapes(): SceneSightRule(
            shows_description=True,
            shows_distant_views_unseen_in_dark=True,
            shows_people=True,
            identifies_people=False,
            shows_items=False,
            shows_objects_unseen_in_dark=False,
        ),
        SeesNothing(): SceneSightRule(
            shows_description=False,
            # 「真っ暗で、何も見えない。」と並べて遠くの景色を出すと食い違う
            shows_distant_views_unseen_in_dark=False,
            shows_people=False,
            identifies_people=False,
            shows_items=False,
            shows_objects_unseen_in_dark=False,
        ),
    }
)


def scene_shows_objects_unseen_in_dark(sight: SightQuality) -> bool:
    return _RULES[sight].shows_objects_unseen_in_dark


def scene_sight_rule(sight: SightQuality) -> SceneSightRule:
    return _RULES[sight]
