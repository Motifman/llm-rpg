"""無人島のシナリオから、その試験が見ない人を外した写しを書き出す。"""

from __future__ import annotations

import re
import shutil
from collections.abc import Collection
from pathlib import Path

SURVIVAL_ISLAND = Path(__file__).parents[2] / "data" / "scenarios" / "survival_island_v5_coop.yaml"


def write_survival_island_without(people: Collection[str], folder: Path) -> Path:
    shutil.copytree(SURVIVAL_ISLAND.parent / "common", folder / "common")
    written = SURVIVAL_ISLAND.read_text(encoding="utf-8")
    for person in people:
        written, removed = re.subn(rf"^  {person}:\n(?:    .*\n)+", "", written, flags=re.MULTILINE)
        assert removed == 1, f"{person} を外せなかった"
    island = folder / SURVIVAL_ISLAND.name
    island.write_text(written, encoding="utf-8")
    return island
