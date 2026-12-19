from __future__ import annotations

import shutil
from pathlib import Path

_COMMON = Path(__file__).parents[3] / "data" / "scenarios" / "common"

SWAMP_AT_NIGHT = """includes: [common/ja_default.yaml]
introduction:
  title: 夜の沼
  text: 島の沼と岸辺。夜になると、沼に大蛇が出る。
spots:
  swamp:
    name: 沼
    description: 葦の茂る浅い沼。
    atmosphere: { lighting: bright }
  shore:
    name: 岸辺
    description: 沼につながる砂の岸辺。
    atmosphere: { lighting: bright }
passages:
  reed_path: { name: 葦の小道, description: 沼と岸辺をつなぐ小道。, ends: [swamp, shore], travel_ticks: 1 }
monster_kinds:
  swamp_snake:
    name: 大蛇
    description: 沼に潜む大蛇。
    max_hp: 20
    attack: { damage: 5, every: 1 }
    senses: { sees_in_dark: true, hears_from: loud }
    temperament: hostile
    flees_below: never
    gives_up_after: 4
monster_spawns:
  night_snake:
    kind: swamp_snake
    count: 1
    home: swamp
    territory: [swamp, shore]
    present_while: { time_of_day_is: night }
characters:
  haru:
    appearance: 測量具を背負った年かさの男
    spawn_spot: swamp
    knows_at_start: [mio]
    known_facts: 沼の様子を見に来た。
    objective: 沼を調べる。
    being: { name: ハル }
  mio:
    appearance: 小柄な若い女
    spawn_spot: shore
    knows_at_start: [haru]
    known_facts: 岸辺で待っている。
    objective: ハルを待つ。
    being: { name: ミオ }
time:
  day_night:
    ticks_per_day: 8
    starts_at: 0
    phases:
      noon: { display: 昼, begins_at: 0, dark: false, announcement: 昼になった。 }
      night: { display: 夜, begins_at: 2, dark: false, announcement: 夜になった。 }
      morning: { display: 朝, begins_at: 5, dark: false, announcement: 朝になった。 }
  weather: null
ending:
  ends_when: { tick_at_least: 100 }
"""


def swamp_at_night(root: Path, scenario: str = SWAMP_AT_NIGHT) -> Path:
    """昼 (tick 0-1)・夜 (2-4)・朝 (5-7) が 8 tick で巡る沼と岸辺。夜のあいだだけ、沼に大蛇が 1 匹いる。ハルは沼、ミオは岸辺に立つ。"""
    shutil.copytree(_COMMON, root / "common", dirs_exist_ok=True)
    path = root / "swamp_at_night.yaml"
    path.write_text(scenario, encoding="utf-8")
    return path
