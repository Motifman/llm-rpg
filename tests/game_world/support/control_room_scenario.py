from __future__ import annotations

import shutil
from pathlib import Path

_COMMON = Path(__file__).parents[1] / "infrastructure" / "scenario" / "data" / "common_for_tests.yaml"

CUT_POWER_SUCCESS = "端末から主配電盤を落とした。"
CUT_POWER_SOUND = "どこかで低い唸りが止まった。"
LIGHTS_WENT_OUT = "機関室の灯りが落ちたらしい。"

UNSEEN_WITNESS = "          witness: unseen\n"
SILENT = "          sound: null\n"

CONTROL_ROOM = """
includes: [common.yaml]
introduction:
  title: 観測所
  text: 観測所の管制室で目を覚ました。
  premises: 観測所には管制室と機関室がある。
flags:
  power_cut: { meaning: 主配電盤が落ちた }
spots:
  control_room:
    name: 管制室
    description: 計器の並ぶ部屋。
    atmosphere: { lighting: bright }
  engine_room:
    name: 機関室
    description: 発電機の唸る部屋。
    atmosphere: { lighting: bright }
passages:
  corridor: { name: 通路, description: 管制室と機関室をつなぐ通路。, ends: [control_room, engine_room], travel_ticks: 1 }
item_specs:
  control_terminal:
    name: 携帯端末
    description: 艦内の設備を遠隔で操作できる小さな端末。
    interactions:
      cut_power:
        display_label: 配電を落とす
        precondition: { all_of: [], failure_text: 端末が反応しなかった。 }
        success_text: 端末から主配電盤を落とした。
        effect:
          sequence:
            steps:
              - raise_flag: power_cut
              - change_atmosphere: { spot: engine_room, lighting: dark }
        perceived_as:
__WITNESS____SOUND____REST__characters:
  aya:
    appearance: 細身の技師
    spawn_spot: control_room
    initial_items: [control_terminal]
    known_facts: 端末で配電を落とせる。
    objective: 気づかれずに配電を落とす。
    being:
      name: アヤ
  ben:
    appearance: 大柄な航法士
    spawn_spot: control_room
    known_facts: 管制室で計器を見張っている。
    objective: 観測所を守る。
    being:
      name: ベン
  chie:
    appearance: 小柄な機関士
    spawn_spot: engine_room
    known_facts: 機関室で発電機を見ている。
    objective: 観測所を守る。
    being:
      name: チエ
outcomes:
  left: { name: 退去, announcement: "{each_person}は観測所を去った。" }
happenings:
  lights_go_out:
    condition: { flag_is_raised: power_cut }
    once: true
    effect: no_effect
    notice:
      announcement_to: { audience: { where: { all_of: [] } }, text: 機関室の灯りが落ちたらしい。 }
ending:
  ends_when: all_outcomes_decided
time:
  day_night: null
  weather: null
"""


def control_room_text(witness: str = UNSEEN_WITNESS, sound: str = SILENT, rest: str = "") -> str:
    return CONTROL_ROOM.replace("__WITNESS__", witness).replace("__SOUND__", sound).replace("__REST__", rest)


def write_control_room(directory: Path, text: str) -> Path:
    shutil.copy(_COMMON, directory / "common.yaml")
    path = directory / "control_room.yaml"
    path.write_text(text, encoding="utf-8")
    return path
