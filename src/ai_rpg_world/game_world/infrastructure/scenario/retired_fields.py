from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

_DELETE = "Delete the line."

FLAG: Final[Mapping[str, str]] = MappingProxyType(
    {"meaning": "nothing in the world read it. Keep the words as a YAML comment (# ...) instead."}
)
GROUPING: Final[Mapping[str, str]] = MappingProxyType(
    {"name": f"nothing in the world showed the name of a grouping. {_DELETE}"}
)
GROUP: Final[Mapping[str, str]] = MappingProxyType(
    {
        "name": f"nothing in the world showed the name of a group. {_DELETE}",
        "shared_description": f"nothing delivered it to the members. {_DELETE}",
    }
)
OUTCOME: Final[Mapping[str, str]] = MappingProxyType(
    {"name": f"an outcome reaches people only through its announcement. {_DELETE}"}
)
WORLD_STAGE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "name": f"nothing in the world showed the name of a world stage. {_DELETE}",
        "description": f"nothing in the world showed the description of a world stage. {_DELETE}",
    }
)
MONSTER_KIND: Final[Mapping[str, str]] = MappingProxyType(
    {"wander_chance": f"monsters do not wander yet, so the chance changed nothing. {_DELETE}"}
)
WEATHER: Final[Mapping[str, str]] = MappingProxyType(
    {"announce_changes": f"a change of weather is not announced to anyone. {_DELETE}"}
)
SURROUNDINGS_TEXTS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "darkening": "nothing delivered it. Nightfall reaches people through the announcement of a day phase"
        f" (time.day_night.phases.<phase>.announcement). {_DELETE}"
    }
)
INTERACTION: Final[Mapping[str, str]] = MappingProxyType(
    {"allows_stealth": f"nothing could be done stealthily, so it changed nothing. {_DELETE}"}
)
RULES: Final[Mapping[str, str]] = MappingProxyType(
    {"stealth": f"nothing could be done stealthily, so the chances changed nothing. {_DELETE}"}
)
