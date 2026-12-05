from __future__ import annotations

import hashlib
import importlib
import inspect
import pkgutil
from pathlib import Path
from typing import Any

import pytest

import ai_rpg_world.game_world.application as game_world_application
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.eventing import EventHandler
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"

NOT_REGISTERED_IN_THE_RUN: dict[str, str] = {
    "DeliverSurroundingsOnArrivalHandler": "知覚のハンドラは、エージェントに届く観測が変わるので、run に入れるかを別に決める (#2442)",
    "DeliverNoticesOnWakingHandler": "知覚のハンドラは、エージェントに届く観測が変わるので、run に入れるかを別に決める (#2442)",
    "DeliverNoticesOnLeavingHandler": "知覚のハンドラは、エージェントに届く観測が変わるので、run に入れるかを別に決める (#2442)",
}


def _handlers_in_game_world_application() -> set[type[EventHandler[Any]]]:
    found: set[type[EventHandler[Any]]] = set()
    for module_info in pkgutil.walk_packages(game_world_application.__path__, f"{game_world_application.__name__}."):
        if ".handlers." not in module_info.name:
            continue
        module = importlib.import_module(module_info.name)
        found |= {
            member
            for _, member in inspect.getmembers(module, inspect.isclass)
            if issubclass(member, EventHandler) and member is not EventHandler and member.__module__ == module.__name__
        }
    return found


@pytest.fixture
def registered_in_the_run(monkeypatch: pytest.MonkeyPatch) -> set[type[EventHandler[Any]]]:
    registered: set[type[EventHandler[Any]]] = set()
    register_handler = CommittedEventsDistributor.register_handler

    def recording(distributor: CommittedEventsDistributor, event_type: Any, handler: EventHandler[Any]) -> None:
        registered.add(type(handler))
        register_handler(distributor, event_type, handler)

    monkeypatch.setattr(CommittedEventsDistributor, "register_handler", recording)
    GameWorldPlay(
        scenario_path=_MINE_VILLAGE_V2,
        scenario=load_scenario(_MINE_VILLAGE_V2),
        scenario_hash=hashlib.sha256(_MINE_VILLAGE_V2.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=MurmuringActionChoosing(),
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=1,
    )
    return registered


class TestGameWorldPlayRegistersEveryHandler:
    """game_world/application の handlers/ にあるハンドラが、理由を書いて外したもののほかは、すべて run の配線に登録されていることを保証する。"""

    def test_every_handler_but_the_listed_ones_is_registered(
        self, registered_in_the_run: set[type[EventHandler[Any]]]
    ) -> None:
        """handlers/ にあるハンドラのうち、廃坑の山村 v2 を組んだ run の配線に登録されていないのは、NOT_REGISTERED_IN_THE_RUN に理由つきで書いたものだけで、そこに書いた名前はどれも handlers/ にあって登録されていない。"""
        missing = {handler.__name__ for handler in _handlers_in_game_world_application() - registered_in_the_run}

        assert missing == set(NOT_REGISTERED_IN_THE_RUN)
