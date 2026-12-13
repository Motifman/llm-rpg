from __future__ import annotations

import hashlib
import importlib
import inspect
import pkgutil
from pathlib import Path
from types import ModuleType
from typing import Any, get_args, get_origin

import pytest

import ai_rpg_world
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
_OLD_WORLD_PACKAGES = frozenset({"application", "domain", "infrastructure", "presentation"})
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
    found: set[type] = set()
    for package_info in pkgutil.iter_modules(ai_rpg_world.__path__, f"{ai_rpg_world.__name__}."):
        if package_info.ispkg and package_info.name.rsplit(".", 1)[1] not in _OLD_WORLD_PACKAGES:
            found |= _handlers_defined_in(importlib.import_module(package_info.name))
    return found


def _events_handled_by(handler: type) -> set[type]:
    for base in getattr(handler, "__orig_bases__", ()):
        if get_origin(base) in _HANDLER_BASES:
            handled = get_args(base)[0]
            return set(get_args(handled)) or {handled}
    raise AssertionError(f"{handler.__name__} は受けるイベントを型引数に書いていない")


@pytest.fixture
def registered_in_the_run(monkeypatch: pytest.MonkeyPatch) -> set[tuple[type, object]]:
    registered: set[tuple[type, object]] = set()

    def recording(register: Any) -> Any:
        def record(self: object, event_type: object, handler: object, *args: Any, **kwargs: Any) -> None:
            registered.add((type(getattr(handler, "__self__", handler)), event_type))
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
    """古い世界のパッケージの外で定義したハンドラが、受けると型引数に書いたイベントのすべてについて、run の配線 (GameWorldPlay) に登録されていることを保証する。"""

    def test_every_handler_is_registered_for_every_event_it_handles(
        self, registered_in_the_run: set[tuple[type, object]]
    ) -> None:
        """application・domain・infrastructure・presentation 以外のパッケージで EventHandler か AsyncEventHandler を継承したクラスは、型引数に書いたイベントのどれについても、廃坑の山村 v2 で組んだ GameWorldPlay の配線に受け手として登録されている。EventHandler[PersonFellEvent | PersonDiedEvent] なら、2 つのイベントの両方に登録されている。"""
        expected = {
            (handler, event) for handler in _handlers_of_the_new_world() for event in _events_handled_by(handler)
        }

        missing = {f"{handler.__name__} <- {event.__name__}" for handler, event in expected - registered_in_the_run}

        assert missing == set()

    def test_handlers_are_registered_only_for_events_they_declare(
        self, registered_in_the_run: set[tuple[type, object]]
    ) -> None:
        """run の配線は、ハンドラを型引数に書いていないイベントに登録しない。型引数と登録が食い違うと、型引数から数える見張りが、本当の登録を見なくなるため。"""
        handlers_registered = {
            (handler, event) for handler, event in registered_in_the_run if issubclass(handler, _HANDLER_BASES)
        }
        declared = {(handler, event) for handler, _ in handlers_registered for event in _events_handled_by(handler)}

        stray = {
            f"{handler.__name__} <- {getattr(event, '__name__', event)}"
            for handler, event in handlers_registered - declared
        }

        assert stray == set()

    def test_handlers_are_found_in_every_package(self) -> None:
        """数え上げは空振りしない。game_world の PlaceDepartedPersonHandler、being の WriteEpisodesHandler、play_session の PassObservationToBeingHandler が、それぞれ見つかる。"""
        names = {handler.__name__ for handler in _handlers_of_the_new_world()}

        assert {"PlaceDepartedPersonHandler", "WriteEpisodesHandler", "PassObservationToBeingHandler"} <= names

    def test_events_are_read_from_the_union_in_the_type_argument(self) -> None:
        """受けるイベントの読み取りは空振りしない。WithdrawFromGroupDecisionHandler は PersonFellEvent と PersonDiedEvent の 2 つ、WriteBackstoryHandler は型の別名 RangeToSummarize を通して 2 つを受ける。"""
        handlers = {handler.__name__: handler for handler in _handlers_of_the_new_world()}

        assert {event.__name__ for event in _events_handled_by(handlers["WithdrawFromGroupDecisionHandler"])} == {
            "PersonFellEvent",
            "PersonDiedEvent",
        }
        assert {event.__name__ for event in _events_handled_by(handlers["WriteBackstoryHandler"])} == {
            "ShortTermMemoryRangeFilledEvent",
            "ShortTermMemoryBackstoryOverdueEvent",
        }
