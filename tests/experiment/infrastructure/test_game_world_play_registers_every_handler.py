from __future__ import annotations

import hashlib
import importlib
import inspect
import pkgutil
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import ai_rpg_world.being as being
import ai_rpg_world.game_world as game_world
import ai_rpg_world.play_session as play_session
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.eventing import AsyncEventHandler, EventDispatcher, EventHandler
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_HANDLER_BASES = (EventHandler, AsyncEventHandler)
_REGISTRATIONS = (
    (CommittedEventsDistributor, "register_handler"),
    (EventDispatcher, "register_required_before_commit"),
    (EventDispatcher, "register_after_commit"),
    (EventDispatcher, "register_async_after_commit"),
)


def _handlers_defined_in(package: ModuleType) -> set[type]:
    found: set[type] = set()
    for module_info in pkgutil.walk_packages(package.__path__, f"{package.__name__}."):
        module = importlib.import_module(module_info.name)
        found |= {
            member
            for _, member in inspect.getmembers(module, inspect.isclass)
            if member.__module__ == module.__name__
            and issubclass(member, _HANDLER_BASES)
            and not inspect.isabstract(member)
        }
    return found


def _handlers_of_the_new_world() -> set[type]:
    return _handlers_defined_in(game_world) | _handlers_defined_in(being) | _handlers_defined_in(play_session)


@pytest.fixture
def registered_in_the_run(monkeypatch: pytest.MonkeyPatch) -> set[type]:
    registered: set[type] = set()

    def recording(register: Any) -> Any:
        def record(self: object, event_type: object, handler: object, *args: Any, **kwargs: Any) -> None:
            registered.add(type(getattr(handler, "__self__", handler)))
            register(self, event_type, handler, *args, **kwargs)

        return record

    for owner, name in _REGISTRATIONS:
        monkeypatch.setattr(owner, name, recording(getattr(owner, name)))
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
    """新しい世界・Being・遊びの進行のパッケージで定義したハンドラが、すべて run の配線 (GameWorldPlay) に登録されていることを保証する。"""

    def test_every_handler_is_registered_in_the_run(self, registered_in_the_run: set[type]) -> None:
        """game_world・being・play_session のどこかで EventHandler か AsyncEventHandler を継承したクラスは、廃坑の山村 v2 で組んだ GameWorldPlay の配線に、どれもイベントの受け手として登録されている。"""
        missing = {handler.__name__ for handler in _handlers_of_the_new_world() - registered_in_the_run}

        assert missing == set()

    def test_handlers_are_found_in_every_package(self) -> None:
        """数え上げは空振りしない。game_world の DecideDeathOutcomeHandler、being の WriteEpisodesHandler、play_session の PassObservationToBeingHandler が、それぞれ見つかる。"""
        names = {handler.__name__ for handler in _handlers_of_the_new_world()}

        assert {"DecideDeathOutcomeHandler", "WriteEpisodesHandler", "PassObservationToBeingHandler"} <= names
