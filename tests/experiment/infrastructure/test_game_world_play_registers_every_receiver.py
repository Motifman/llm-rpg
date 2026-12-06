from __future__ import annotations

import hashlib
import importlib
import inspect
import pkgutil
from pathlib import Path
from types import ModuleType
from typing import Any, get_type_hints

import pytest

import ai_rpg_world
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.application.committed_events_distributor import (
    CommittedEventsDistributor,
    CommittedEventsReceiver,
)
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_OLD_WORLD_PACKAGES = frozenset({"application", "domain", "infrastructure", "presentation"})
_UNREGISTERED_RECEIVERS_ALLOWED: frozenset[str] = frozenset()


def _parameter_types(method: Any) -> tuple[object, ...]:
    hints = get_type_hints(method)
    names = [name for name in inspect.signature(method).parameters if name != "self"]
    return (*(hints.get(name) for name in names), hints.get("return"))


_RECEIVING_COMMITTED_EVENTS = _parameter_types(CommittedEventsReceiver.receive)


def _receives_committed_events(member: type) -> bool:
    receive = getattr(member, "receive", None)
    return (
        inspect.isfunction(receive)
        and not getattr(member, "_is_protocol", False)
        and _parameter_types(receive) == _RECEIVING_COMMITTED_EVENTS
    )


def _receivers_defined_in(package: ModuleType) -> set[type]:
    found: set[type] = set()
    for module_info in pkgutil.walk_packages(package.__path__, f"{package.__name__}."):
        module = importlib.import_module(module_info.name)
        found |= {
            member
            for _, member in inspect.getmembers(module, inspect.isclass)
            if member.__module__ == module.__name__ and _receives_committed_events(member)
        }
    return found


def _receivers_of_the_new_world() -> set[type]:
    found: set[type] = set()
    for package_info in pkgutil.iter_modules(ai_rpg_world.__path__, f"{ai_rpg_world.__name__}."):
        if package_info.ispkg and package_info.name.rsplit(".", 1)[1] not in _OLD_WORLD_PACKAGES:
            found |= _receivers_defined_in(importlib.import_module(package_info.name))
    return found


@pytest.fixture
def receivers_registered_in_the_run(monkeypatch: pytest.MonkeyPatch) -> set[type]:
    registered: set[type] = set()
    register = CommittedEventsDistributor.register_receiver

    def record(self: CommittedEventsDistributor, receiver: CommittedEventsReceiver) -> None:
        registered.add(type(receiver))
        register(self, receiver)

    monkeypatch.setattr(CommittedEventsDistributor, "register_receiver", record)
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


class TestGameWorldPlayRegistersEveryReceiver:
    """古い世界のパッケージの外で定義した、確定した出来事の受け手 (CommittedEventsReceiver と同じ形の receive を持つクラス) が、run の配線 (GameWorldPlay) に登録されていることを保証する。"""

    def test_every_receiver_of_committed_events_is_registered(self, receivers_registered_in_the_run: set[type]) -> None:
        """ai_rpg_world 直下の application・domain・infrastructure・presentation (古い世界) 以外のパッケージで、receive が CommittedEventsReceiver.receive と同じ型の引数と戻り値を持つクラスは、廃坑の山村 v2 で組んだ GameWorldPlay で CommittedEventsDistributor.register_receiver に渡される。"""
        missing = {
            receiver.__name__
            for receiver in _receivers_of_the_new_world() - receivers_registered_in_the_run
            if receiver.__name__ not in _UNREGISTERED_RECEIVERS_ALLOWED
        }

        assert missing == set()

    def test_receivers_are_found_by_the_shape_of_receive(self) -> None:
        """数え上げは空振りしない。DeliverPerceptionOfCommittedEvents は受け手として見つかる。"""
        assert "DeliverPerceptionOfCommittedEvents" in {receiver.__name__ for receiver in _receivers_of_the_new_world()}

    def test_other_protocols_named_receive_are_not_taken_for_receivers(self) -> None:
        """receive という名前でも、確定した出来事の組を受けない別の受け口 (観測を Being に渡す HandObservationToBeing、選べなかった選択を数える _MisfitChoicesNotCounted、プロトコルそのもの) は受け手に数えない。"""
        names = {receiver.__name__ for receiver in _receivers_of_the_new_world()}

        assert names.isdisjoint(
            {"HandObservationToBeing", "_MisfitChoicesNotCounted", "CommittedEventsReceiver", "ObservationReceiver"}
        )
