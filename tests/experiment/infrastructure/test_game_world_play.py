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
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
from ai_rpg_world.game_world.domain.value_object import Damage, MonsterId, MonsterSpawnId, PersonId, SpotId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts.occupant import MonsterBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.play_session.domain.turn_rounds import RoundLimitReached
from tests.game_world.support.mine_with_beasts import BEASTS, mine_with_beasts

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"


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


def _play(completion: MurmuringActionChoosing, *, round_limit: int, scenario: Path = _MINE_VILLAGE_V2) -> GameWorldPlay:
    return GameWorldPlay(
        scenario_path=scenario,
        scenario=load_scenario(scenario),
        scenario_hash=hashlib.sha256(scenario.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=completion,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=round_limit,
    )


class TestGameWorldPlay:
    """GameWorldPlay が、本番の部品で廃坑の山村 v2 を組み、世界で起きたことを Being の次の場面まで届けることを保証する。"""

    def test_what_someone_said_reaches_the_others_next_prompt(self) -> None:
        """1 巡り目に全員がふつうの声で「ふむ」と言うと、2 巡り目のだれかのプロンプトの【直近の出来事】に、ほかの人の「ふむ」が届いている。"""
        completion = _RecordingMurmurs()

        result = _play(completion, round_limit=2).play()

        assert isinstance(result.stopped.reason, RoundLimitReached)
        second_round = completion.prompts[4:]
        assert any("が「ふむ」と言った。" in prompt for prompt in second_round)

    def test_prompt_carries_the_worlds_recent_events_preamble_and_closing(self) -> None:
        """本番の部品で組むと、【直近の出来事】の頭に世界の前置き「観測（世界から届いた事象）と、あなた自身の行動が時系列に並ぶ。」が、末尾に世界の締めの文が来る。"""
        completion = _RecordingMurmurs()

        _play(completion, round_limit=1).play()

        first = completion.prompts[0]
        assert "【直近の出来事】\n観測（世界から届いた事象）と、あなた自身の行動が時系列に並ぶ。\n" in first
        assert first.rstrip().endswith("利用可能なツールから、次に取るべき 1 つの行動だけを選んでください。")

    def test_last_tick_and_turns_are_counted_after_the_play(self) -> None:
        """2 巡り回すと、最後の tick は 2 で、4 人ぶん 8 ターンを終えたと数える。"""
        result = _play(MurmuringActionChoosing(), round_limit=2).play()

        assert (result.last_tick.value, result.finished_turns) == (2, 8)

    def test_name_learned_in_the_world_reaches_the_beings_roster(self) -> None:
        """本番の部品で組んで始めたあと、世界でハルがゲンの名前を知って確定すると、ハルを動かす Being の名簿にゲンが名前つきで載る。"""
        play = _play(MurmuringActionChoosing(), round_limit=1)
        play._start(play._start_command)

        play._scope.run(lambda world: world.aggregates().names_known_by(PersonId("haru")).learn(PersonId("gen")))

        haru = play._play_scope.run(lambda session: session.casts().get(play.world).being_of(PersonId("haru")))
        roster = play._being_scope.run(lambda session: session.acquaintances().get(haru))
        assert [(known.name, known.knows_name) for known in roster.acquaintances if known.name == "ゲン"] == [
            ("ゲン", True)
        ]

    def test_beast_killed_in_the_world_is_noted_and_its_loot_left(self, tmp_path: Path) -> None:
        """本番の部品で組んだ、坑道の獣がカンテラの油を 1 つ落とす世界で、獣 (1) が死んで確定すると、湧きの帳簿に倒した記録が書かれ、死んだ北の坑道の地面に油が置かれる。"""
        mine_with_beasts(
            tmp_path,
            BEASTS.replace(
                "    gives_up_after: 4\n", "    gives_up_after: 4\n    drops: [{ item_spec: lamp_oil, count: 1 }]\n", 1
            ),
        )
        play = _play(MurmuringActionChoosing(), round_limit=1, scenario=tmp_path / "mine_with_beasts.yaml")
        play._start(play._start_command)

        def struck(world: WorldSession) -> None:
            beast = MonsterId("tunnel_beasts_1")
            where = WhereItHappened.to(MonsterBody(beast), world.facts())
            world.aggregates().monster(beast).take_damage(Damage(60), PersonId("haru"), WorldTick(0), happened=where)

        play._scope.run(struck)

        def killed_and_dropped(world: WorldSession) -> tuple[bool, int]:
            facts = world.facts()
            return (
                facts.monster_spawn_records().was_killed(MonsterSpawnId("tunnel_beasts")),
                len(facts.ground_items(SpotId("north_tunnel")).items()),
            )

        assert play._scope.run(killed_and_dropped) == (True, 1)
