from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

from ai_rpg_world.being.application.choose_action import ActionChoosingCompletion, ActionChoosingReply
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.person import Died, WorldHappening
from ai_rpg_world.game_world.domain.rules.death_rule import DeathRule
from ai_rpg_world.game_world.domain.value_object import Damage, PersonId, Ticks
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
HARU = PersonId("haru")
_OUTCOME_ALREADY_DECIDED = ("DecideDeathOutcomeHandler", "GAME_WORLD.OUTCOME_ALREADY_DECIDED")


def _haru_decided_dead_and_dies_in_one_commit(session: WorldSession) -> None:
    """#2444 の場面: 作者の反応が結末を決めたのと同じ確定でハルが死ぬと、あとから動く DecideDeathOutcomeHandler は断られる。"""
    aggregates = session.aggregates()
    now = session.facts().now()
    aggregates.outcomes().decide(HARU, Died(), now)
    vitals = aggregates.vitals(HARU)
    vitals.take_damage(Damage(10_000), now, WorldHappening())
    vitals.pass_time(now, DeathRule(grace=Ticks(0)), session.facts().rules().hunger)


class _ChoosingThatFirstKillsHaru(ActionChoosingCompletion):
    def __init__(self) -> None:
        self._murmuring = MurmuringActionChoosing()
        self.play: GameWorldPlay | None = None

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        if self.play is not None:
            play, self.play = self.play, None
            play._scope.run(_haru_decided_dead_and_dies_in_one_commit)
        return self._murmuring.choose_action(messages, tools, reasoning_off=reasoning_off)


def _play(
    root: Path, choosing: ActionChoosingCompletion, *, resuming: bool = False, round_limit: int = 2
) -> GameWorldPlay:
    shutil.copytree(_MINE_VILLAGE_V2.parent / "common", root / "common", dirs_exist_ok=True)
    scenario = root / _MINE_VILLAGE_V2.name
    shutil.copyfile(_MINE_VILLAGE_V2, scenario)
    return GameWorldPlay(
        scenario_path=scenario,
        scenario=load_scenario(scenario),
        scenario_hash=hashlib.sha256(scenario.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=choosing,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=round_limit,
        turns_at_once=False,
        world_path=root / "world.sqlite",
        beings_path=root / "beings.sqlite",
        resuming=resuming,
    )


def _play_where_haru_is_decided_dead_and_dies(root: Path) -> GameWorldPlay:
    choosing = _ChoosingThatFirstKillsHaru()
    play = _play(root, choosing)
    choosing.play = play
    return play


class TestGameWorldPlayCountsRefusedHandlers:
    """GameWorldPlay の run の配線で、世界に断られたハンドラの数が、遊びの結果にハンドラの名前と error_code ごとに残ることを保証する。"""

    def test_handler_refused_during_the_run_is_counted_by_name_and_error_code(self, tmp_path: Path) -> None:
        """廃坑の山村 v2 の run の最初の選択の最中に、ハルの結末を Died に決めたのと同じ確定でハルが死ぬと、遊びの結果に DecideDeathOutcomeHandler が GAME_WORLD.OUTCOME_ALREADY_DECIDED で 1 回断られたと残る。"""
        play = _play_where_haru_is_decided_dead_and_dies(tmp_path)

        result = play.play()

        assert result.refused_handlers == {_OUTCOME_ALREADY_DECIDED: 1}

    def test_run_without_refusals_counts_none(self, tmp_path: Path) -> None:
        """だれも死なずに巡りの上限まで回った run では、遊びの結果の断られたハンドラは空。"""
        play = _play(tmp_path, MurmuringActionChoosing())

        result = play.play()

        assert result.refused_handlers == {}

    def test_resumed_run_counts_only_its_own_refusals(self, tmp_path: Path) -> None:
        """ハンドラが 1 回断られた run を止めたあと、同じ world.sqlite と beings.sqlite から続けた run の結果には、前の run で断られた分が入らない。"""
        _play_where_haru_is_decided_dead_and_dies(tmp_path).play()

        resumed = _play(tmp_path, MurmuringActionChoosing(), resuming=True)

        assert resumed.play().refused_handlers == {}
