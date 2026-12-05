"""run の配線 (GameWorldPlay) を本番の部品で組んだとき、本物の廃坑の山村 v2 の獣がねぐらにいて、獣が時間の進みとともに動いて人を襲い、襲われた人の次のプロンプトに届くことを保証する。"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Any

from ai_rpg_world.being.application.choose_action import ActionChoosingReply
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.domain.monster import Resting
from ai_rpg_world.game_world.domain.value_object import HitPoints, MonsterId, SpotId
from ai_rpg_world.game_world.domain.whereabouts import MonsterBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.mine_with_beasts import mine_with_beasts

_ONE_BEAST_AT_THE_SHAFT_HEAD = """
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
  shaft_beast: { kind: mine_beast, count: 1, home: north_shaft_head, territory: [north_shaft_head] }
"""


class _RecordingMurmurs(MurmuringActionChoosing):
    def __init__(self) -> None:
        super().__init__()
        self.prompts: list[str] = []
        self._prompts_lock = threading.Lock()

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._prompts_lock:
            self.prompts.append(messages[-1]["content"])
        return super().choose_action(messages, tools, reasoning_off=reasoning_off)


def test_beast_attacks_a_person_every_tick_and_the_victim_is_told(tmp_path: Path) -> None:
    """ハルとミオが立つ北の竪坑口にねぐらのある坑道の獣は、1 巡り目のあとの時間の進みで 1 人を 15 襲う。2 巡り目のプロンプトで、襲われた人には「坑道の獣に襲われた。」と HP 85/100 (前回 -15) が、そばの人には襲いかかった文が、離れた 2 人には唸り声が届く。"""
    mine_with_beasts(tmp_path, _ONE_BEAST_AT_THE_SHAFT_HEAD)
    scenario = tmp_path / "mine_with_beasts.yaml"
    murmurs = _RecordingMurmurs()
    play = GameWorldPlay(
        scenario_path=scenario,
        scenario=load_scenario(scenario),
        scenario_hash=hashlib.sha256(scenario.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=murmurs,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=2,
    )

    play.play()

    second_round = murmurs.prompts[4:]
    victims = [prompt for prompt in second_round if "] 坑道の獣に襲われた。" in prompt]
    assert len(victims) == 1
    assert "HP: 良好（85/100）、前回 -15" in victims[0]
    assert any(
        "] 坑道の獣がミオに襲いかかった。" in prompt or "] 坑道の獣がハルに襲いかかった。" in prompt
        for prompt in second_round
    )
    assert sum("] どこかで獣の唸り声がした。" in prompt for prompt in second_round) == 2


_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"


def test_real_mine_village_v2_puts_three_beasts_asleep_in_their_dens(tmp_path: Path) -> None:
    """本物の mine_village_v2.yaml を GameWorldPlay で 1 巡り回すと、world.sqlite の坑道の獣 3 匹は北の坑道・南の坑道・中層の分岐で、HP 60/60 のまま眠っている。"""
    scenario_hash = hashlib.sha256(_MINE_VILLAGE_V2.read_bytes()).hexdigest()
    GameWorldPlay(
        scenario_path=_MINE_VILLAGE_V2,
        scenario=load_scenario(_MINE_VILLAGE_V2),
        scenario_hash=scenario_hash,
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=MurmuringActionChoosing(),
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=1,
        world_path=tmp_path / "world.sqlite",
        beings_path=tmp_path / "beings.sqlite",
    ).play()

    store = SqliteWorldStore.open(
        tmp_path / "world.sqlite",
        scenario_hash=scenario_hash,
        design=load_scenario(_MINE_VILLAGE_V2).design,
        random=SeedableRandomSource(0),
    )
    try:
        beasts = CommandScope(store, CommittedEventsDistributor()).run(
            lambda session: {
                monster: (
                    session.facts().whereabouts().spot_of(MonsterBody(MonsterId(monster))),
                    session.facts().monster(MonsterId(monster)).health(),
                    session.facts().monster(MonsterId(monster)).state(),
                )
                for monster in ("north_beast_1", "south_beast_1", "deep_beast_1")
            }
        )
    finally:
        store.close()

    assert beasts == {
        "north_beast_1": (SpotId("north_tunnel"), HitPoints(60, 60), Resting()),
        "south_beast_1": (SpotId("south_tunnel"), HitPoints(60, 60), Resting()),
        "deep_beast_1": (SpotId("mid_junction"), HitPoints(60, 60), Resting()),
    }
