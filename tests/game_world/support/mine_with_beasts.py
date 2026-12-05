from __future__ import annotations

import shutil
from pathlib import Path

from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"

UNDERGROUND = (
    "north_shaft_bottom",
    "north_tunnel",
    "south_tunnel",
    "south_adit_end",
    "miners_rest",
    "tool_store",
    "mid_junction",
    "machine_room",
    "gas_chamber",
    "lower_shortcut",
    "timber_passage",
    "lift_landing",
)
UNDERGROUND_TERRITORY = f"[{', '.join(UNDERGROUND)}]"

BEASTS = """
monster_kinds:
  mine_beast:
    name: 坑道の獣
    description: 坑道の闇に棲みついた、熊ほどの大きさの獣。
    max_hp: 60
    attack: { damage: 15, every: 1 }
    senses: { sees_in_dark: true, hears_from: loud }
    temperament: hostile
    flees_below: never
    gives_up_after: 4
    wander_chance: 0
monster_spawns:
  tunnel_beasts: { kind: mine_beast, count: 2, home: north_tunnel, territory: UNDERGROUND }
  landing_beast: { kind: mine_beast, count: 1, home: lift_landing, territory: UNDERGROUND }
""".replace("UNDERGROUND", UNDERGROUND_TERRITORY)


def mine_with_beasts(root: Path, beasts: str = BEASTS, happening: str = "") -> WorldDesign:
    """廃坑の山村 v2 の、薄暗い北の坑道に坑道の獣 2 匹、暗い昇降機の乗り場に 1 匹を足した世界。happening は出来事の先頭に足す。"""
    shutil.copytree(_SCENARIOS / "common", root / "common")
    scenario = root / "mine_with_beasts.yaml"
    mine = (
        (_SCENARIOS / "mine_village_v2.yaml")
        .read_text(encoding="utf-8")
        .replace("happenings:\n", "happenings:\n" + happening, 1)
    )
    scenario.write_text(mine + beasts, encoding="utf-8")
    return load_scenario(scenario).design
