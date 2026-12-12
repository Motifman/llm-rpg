from __future__ import annotations

import shutil
from pathlib import Path

from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_COMMON = Path(__file__).parents[1] / "infrastructure" / "scenario" / "data" / "common_for_tests.yaml"

OBSERVATORY = """
includes: [common.yaml]
introduction:
  title: 観測所
  text: 観測所の食堂で目を覚ました。
  premises: 観測所には食堂と機関室がある。
spots:
  hall:
    name: 食堂
    description: 観測所の食堂。
    atmosphere: { lighting: bright }
    objects:
      position_board:
        name: 位置表示盤
        description: 壁の位置表示盤。
        interactions:
          read_board:
            display_label: 表示を見る
            precondition: { all_of: [], failure_text: 動かなかった。 }
            success_text:
              text: 位置表示盤には、食堂に {hall} 人、機関室に {engine} 人と出ている。
              reads:
                hall: { people_count: { where: { is_at_spot: { who: each_person, spot: hall } } } }
                engine: { people_count: { where: { is_at_spot: { who: each_person, spot: machine_room } } } }
      duty_roster:
        name: 当番表
        description: 壁に掛かった当番表。
        state_keys:
          note: { kind: written_text, initial: null }
        looks:
          - when: { all_of: [] }
            text:
              text: 「{written}」と書いてある
              reads:
                written: { object_value: duty_roster.note, when_empty: 何も書かれていない }
        interactions:
          write_note:
            display_label: 当番表に書く
            precondition: { all_of: [], failure_text: 動かなかった。 }
            arguments: { body: { text: 当番表に書く文 } }
            effect: { write_text: { key: duty_roster.note, body_argument: body } }
            success_text:
              text: 当番表に「{written}」と書いた。
              reads:
                written: { object_value: duty_roster.note, when_empty: まだ何も書かれていない }
          read_roster:
            display_label: 当番表を読む
            precondition: { all_of: [], failure_text: 動かなかった。 }
            success_text:
              text: 当番表には「{written}」とある。
              reads:
                written: { object_value: duty_roster.note, when_empty: まだ何も書かれていない }
  machine_room:
    name: 機関室
    description: 観測所の機関室。
    atmosphere: { lighting: bright }
passages:
  corridor: { name: 廊下, description: 食堂と機関室をつなぐ廊下。, ends: [hall, machine_room], travel_ticks: 1 }
characters:
  haru:
    appearance: 年かさの男
    spawn_spot: hall
    known_facts: 観測所の当番。
    objective: 観測所を見回る。
    being: { name: ハル }
  mio:
    appearance: 小柄な若い女
    spawn_spot: hall
    known_facts: 観測所の当番。
    objective: 観測所を見回る。
    being: { name: ミオ }
outcomes:
  done: { name: 見回り終わり, announcement: "{each_person}は見回りを終えた。" }
ending:
  ends_when: all_outcomes_decided
time:
  day_night: null
  weather: null
"""


def load_observatory(tmp_path: Path, text: str = OBSERVATORY) -> WorldDesign:
    shutil.copy(_COMMON, tmp_path / "common.yaml")
    path = tmp_path / "observatory.yaml"
    path.write_text(text, encoding="utf-8")
    return load_scenario(path).design
