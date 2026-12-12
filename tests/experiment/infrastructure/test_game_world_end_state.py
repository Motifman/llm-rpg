from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.domain.value_object import PersonId
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_HASH = hashlib.sha256(_MINE_VILLAGE_V2.read_bytes()).hexdigest()


def _play(out: Path, choosing: Any, *, round_limit: int) -> GameWorldPlay:
    return GameWorldPlay(
        scenario_path=_MINE_VILLAGE_V2,
        scenario=load_scenario(_MINE_VILLAGE_V2),
        scenario_hash=_HASH,
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=choosing, episode_writer=ScriptedEpisodeWriter(), backstory_writer=ScriptedBackstoryWriter()
        ),
        round_limit=round_limit,
        world_path=out / "world.sqlite",
        beings_path=out / "beings.sqlite",
    )


def _stored_beings(out: Path, kind: str) -> dict[str, list[dict[str, Any]]]:
    with sqlite3.connect(out / "beings.sqlite") as connection:
        rows = connection.execute("SELECT being_id, state FROM being_state WHERE kind = ?", (kind,)).fetchall()
    stored: dict[str, list[dict[str, Any]]] = {}
    for being_id, state in rows:
        stored.setdefault(being_id, []).append(json.loads(state))
    return stored


def _reopened_tick(out: Path) -> int:
    store = SqliteWorldStore.open(
        out / "world.sqlite",
        scenario_hash=_HASH,
        design=load_scenario(_MINE_VILLAGE_V2).design,
        random=SeedableRandomSource(0),
    )
    try:
        return CommandScope(store, CommittedEventsDistributor()).run(lambda session: session.facts().now().value)
    finally:
        store.close()


class TestEndStateOfTheGameWorld:
    """GameWorldPlay が、run の終わりの世界を world.sqlite に、各 Being の人柄と記憶を beings.sqlite に残し、ほかに記憶の写しを書かないことを保証する。"""

    def test_world_file_can_be_reopened_at_the_last_tick(self, tmp_path: Path) -> None:
        """3 巡り回したあと、OUT/world.sqlite を開き直すと、世界の時刻は 3 で、ゲンの居場所が読める。"""
        _play(tmp_path, MurmuringActionChoosing(), round_limit=3).play()

        store = SqliteWorldStore.open(
            tmp_path / "world.sqlite",
            scenario_hash=_HASH,
            design=load_scenario(_MINE_VILLAGE_V2).design,
            random=SeedableRandomSource(0),
        )
        try:
            now, where = CommandScope(store, CommittedEventsDistributor()).run(
                lambda session: (
                    session.facts().now().value,
                    session.aggregates().whereabouts().spot_of(PersonBody(PersonId("gen"))),
                )
            )
        finally:
            store.close()
        assert now == 3
        assert where is not None

    def test_beings_file_holds_each_persona_and_memory_and_no_copy_is_written(self, tmp_path: Path) -> None:
        """2 巡り回したあと、beings.sqlite から 4 人の人柄と、ゲンの短期記憶、環境を離れるとき (ターン 2) に書いた目次のあるエピソード 1 件が読め、OUT に beings/ のディレクトリはできない。"""
        _play(tmp_path, MurmuringActionChoosing(), round_limit=2).play()

        beings = _stored_beings(tmp_path, "being")
        assert {being_id: states[0]["persona"]["name"] for being_id, states in beings.items()} == {
            "gen": "ゲン",
            "haru": "ハル",
            "mio": "ミオ",
            "sayo": "サヨ",
        }
        assert _stored_beings(tmp_path, "short_term_memory")["gen"][0]["experiences"]
        episodes = _stored_beings(tmp_path, "episode").get("gen", [])
        assert [episode["written_turn"] for episode in episodes] == [2]
        assert all(episode["index"]["summary"] for episode in episodes)
        assert not (tmp_path / "beings").exists()

    def test_play_that_raised_still_leaves_both_files(self, tmp_path: Path) -> None:
        """5 巡り回したあと、Being を世界から離すところで例外が出て遊びが止まっても、5 tick の世界の world.sqlite と、4 人の短期記憶の入った beings.sqlite が残る。"""
        play = _play(tmp_path, MurmuringActionChoosing(), round_limit=5)

        def leaving_fails(command: object) -> None:
            raise RuntimeError("leaving failed")

        play._end_play = leaving_fails  # type: ignore[assignment,method-assign]

        with pytest.raises(RuntimeError, match="leaving failed"):
            play.play()

        assert _reopened_tick(tmp_path) == 5
        assert sorted(_stored_beings(tmp_path, "short_term_memory")) == ["gen", "haru", "mio", "sayo"]

    def test_memory_is_written_even_when_stopping_the_writers_fails(self, tmp_path: Path) -> None:
        """裏の書き起こしを止めるところで例外が出ても、4 人の短期記憶は beings.sqlite に残り、例外はそのまま上に出る。"""
        play = _play(tmp_path, MurmuringActionChoosing(), round_limit=2)
        original_shutdown = play.memory_writing.shutdown

        def shutdown_fails() -> None:
            original_shutdown()
            raise RuntimeError("writers did not stop")

        play.memory_writing.shutdown = shutdown_fails  # type: ignore[method-assign]

        with pytest.raises(RuntimeError, match="writers did not stop"):
            play.play()

        assert sorted(_stored_beings(tmp_path, "short_term_memory")) == ["gen", "haru", "mio", "sayo"]
