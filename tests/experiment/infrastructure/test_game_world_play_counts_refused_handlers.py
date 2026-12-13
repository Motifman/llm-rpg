from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ai_rpg_world.being.application.choose_action import ActionChoosingCompletion, ActionChoosingReply
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.eventing import EventHandler
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.exception.person_exception import OutcomeAlreadyDecidedException
from ai_rpg_world.game_world.domain.person import PersonDiedEvent, WorldHappening
from ai_rpg_world.game_world.domain.rules.death_rule import DeathRule
from ai_rpg_world.game_world.domain.value_object import Damage, PersonId, Ticks
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
HARU = PersonId("haru")
MIO = PersonId("mio")
_OUTCOME_ALREADY_DECIDED = ("_RefusesEveryDeath", "GAME_WORLD.OUTCOME_ALREADY_DECIDED")


class _RefusesEveryDeath(EventHandler[PersonDiedEvent]):
    def handle(self, event: PersonDiedEvent) -> None:
        raise OutcomeAlreadyDecidedException(f"{event.person.value} already has an outcome")


def _dies(person: PersonId) -> Callable[[WorldSession], None]:
    def work(session: WorldSession) -> None:
        aggregates = session.aggregates()
        now = session.facts().now()
        vitals = aggregates.vitals(person)
        vitals.take_damage(Damage(10_000), now, WorldHappening())
        vitals.pass_time(now, DeathRule(grace=Ticks(0)), session.facts().rules().hunger)

    return work


class _ChoosingThatFirstKills(ActionChoosingCompletion):
    def __init__(self, person: PersonId) -> None:
        self._murmuring = MurmuringActionChoosing()
        self._person = person
        self.play: GameWorldPlay | None = None

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        if self.play is not None:
            play, self.play = self.play, None
            play._scope.run(_dies(self._person))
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


def _play_where_a_handler_refuses_the_death(root: Path, person: PersonId, *, resuming: bool = False) -> GameWorldPlay:
    """世界が断る反応を、死んだことに 1 つ足して、run の最初の選択の最中に人を死なせる。"""
    choosing = _ChoosingThatFirstKills(person)
    play = _play(root, choosing, resuming=resuming)
    play._distributor.register_handler(PersonDiedEvent, _RefusesEveryDeath())
    choosing.play = play
    return play


class TestGameWorldPlayCountsRefusedHandlers:
    """GameWorldPlay の run の配線で、世界に断られたハンドラの数が、遊びの結果にハンドラの名前と error_code ごとに残ることを保証する。"""

    def test_handler_refused_during_the_run_is_counted_by_name_and_error_code(self, tmp_path: Path) -> None:
        """廃坑の山村 v2 の run の最初の選択の最中にハルが死に、死んだことへの反応が GAME_WORLD.OUTCOME_ALREADY_DECIDED で断られると、遊びの結果にその反応の名前と error_code で 1 回と残る。"""
        play = _play_where_a_handler_refuses_the_death(tmp_path, HARU)

        result = play.play()

        assert result.refused_handlers == {_OUTCOME_ALREADY_DECIDED: 1}

    def test_run_without_refusals_counts_none(self, tmp_path: Path) -> None:
        """だれも死なずに巡りの上限まで回った run では、遊びの結果の断られたハンドラは空。"""
        play = _play(tmp_path, MurmuringActionChoosing())

        result = play.play()

        assert result.refused_handlers == {}

    def test_resumed_run_counts_only_its_own_refusals(self, tmp_path: Path) -> None:
        """ハルの死への反応が 1 回断られた run を止め、同じ world.sqlite と beings.sqlite から続けた run でミオの死への反応が 1 回断られると、続けた run の結果には 2 回ではなく 1 回と残る。"""
        first = _play_where_a_handler_refuses_the_death(tmp_path, HARU).play()

        resumed = _play_where_a_handler_refuses_the_death(tmp_path, MIO, resuming=True).play()

        assert (first.refused_handlers, resumed.refused_handlers) == (
            {_OUTCOME_ALREADY_DECIDED: 1},
            {_OUTCOME_ALREADY_DECIDED: 1},
        )
