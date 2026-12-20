from __future__ import annotations

import hashlib
import re
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any, final

import pytest

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from tests.support.survival_island_with_fewer_people import SURVIVAL_ISLAND, write_survival_island_without

_TO_THE_PATH = ("拠点", "河口", "川の上流", "高地の泉", "山麓", "山道")
_OUTINGS: Mapping[str, tuple[tuple[str, ...], str]] = {
    "ノア": ((*_TO_THE_PATH, "崖の見張り台"), "山道"),
    "カイ": ((*_TO_THE_PATH, "山頂"), "崖の見張り台"),
    "リオ": (("岩礁海岸",), "難破船の浜"),
    "エイダ": ((*_TO_THE_PATH[:-1], "洞窟の入口", "洞窟の内部"), "洞窟の入口"),
}


@final
class _GoingOutAndTryingToLeave(ActionChoosingCompletion):
    """1 人ずつ決めた場所へ歩き、道がふさがっているあいだは待ち、ふさがっていた道が通れるようになったら戻る。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._steps_taken = dict.fromkeys(_OUTINGS, 0)
        self.prompts: dict[str, list[str]] = {name: [] for name in _OUTINGS}

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        (name,) = [name for name in _OUTINGS if f"あなたは{name}" in messages[0]["content"]]
        prompt = messages[-1]["content"]
        route, way_out = _OUTINGS[name]
        with self._lock:
            self.prompts[name].append(prompt)
            taken = self._steps_taken[name]
            was_closed = any(_closed(earlier, way_out) for earlier in self.prompts[name][:-1])
            if taken < len(route):
                destination = route[taken]
            elif taken == len(route) and was_closed and not _closed(prompt, way_out):
                destination = way_out
            else:
                return _calls("wait", {})
            self._steps_taken[name] += 1
        return _calls("travel_to", {"destination": destination})


def _calls(tool: str, arguments: dict[str, Any]) -> ActionChoosingReply:
    return ActionChoosingReply(tool_call=ToolCallReply(tool_name=tool, arguments=arguments, call_id="call"))


def _closed(prompt: str, destination: str) -> bool:
    return f'→ "{destination}"（通行不可' in prompt


def _here(prompt: str) -> str:
    found = re.search(r"^現在地: (\S+)", prompt, re.MULTILINE)
    assert found is not None
    return found.group(1)


def _hit_points(prompt: str) -> str:
    found = re.search(r"HP: \S+（(\d+/\d+)）", prompt)
    assert found is not None
    return found.group(1)


def _clock(prompt: str) -> str:
    found = re.search(r"^現在時刻: (.+)$", prompt, re.MULTILINE)
    assert found is not None
    return found.group(1)


def _play(scenario_path: Path, rounds: int) -> dict[str, list[str]]:
    choosing = _GoingOutAndTryingToLeave()
    GameWorldPlay(
        scenario_path=scenario_path,
        scenario=load_scenario(scenario_path),
        scenario_hash=hashlib.sha256(scenario_path.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(random_seed=42),
        writers=GameWorldWriters(
            action_choosing=choosing,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=rounds,
    ).play()
    return choosing.prompts


def _closed_and_reopened(prompts: list[str], destination: str) -> tuple[str, str]:
    """道がふさがって見えた最初の時刻と、そのあと初めて通れると見えた時刻。"""
    closed_from = next(i for i, prompt in enumerate(prompts) if _closed(prompt, destination))
    reopened = next(prompt for prompt in prompts[closed_from:] if f'→ "{destination}"（通行可' in prompt)
    return _clock(prompts[closed_from]), _clock(reopened)


class TestStorm:
    """無人島の嵐が Day 2 の朝に来て半日続き、海と崖に面した 3 本の道を閉じ、過ぎると開くことを、本物の run の配線で保証する。"""

    @pytest.fixture(scope="class")
    def prompts(self) -> dict[str, list[str]]:
        return _play(SURVIVAL_ISLAND, rounds=80)

    @pytest.mark.parametrize(
        ("name", "destination"), [("リオ", "難破船の浜"), ("ノア", "山道"), ("カイ", "崖の見張り台")]
    )
    def test_storm_closes_the_exposed_paths_for_half_a_day(
        self, prompts: dict[str, list[str]], name: str, destination: str
    ) -> None:
        """岩礁から浜、見張り台から山道、山頂から見張り台への道は、Day 2 の 6:00 に通行不可になり、18:00 に通れるように戻る。"""
        assert _closed_and_reopened(prompts[name], destination) == ("Day 2 6:00", "Day 2 18:00")

    def test_person_stranded_on_the_lookout_is_worn_down_by_the_storm_and_gets_out(
        self, prompts: dict[str, list[str]]
    ) -> None:
        """見張り台へ着き、嵐のあいだ閉じこめられた人は、吹きさらしで HP を 12 失い、嵐のあとに山道へ出る。"""
        stranded = [prompt for prompt in prompts["ノア"] if _closed(prompt, "山道")]

        assert {_here(prompt) for prompt in stranded} == {"崖の見張り台"}
        assert all(_closed(prompt, "山頂") for prompt in stranded)
        assert _here(prompts["ノア"][-1]) == "山道"
        assert _hit_points(prompts["ノア"][0]) == "100/100"
        assert _hit_points(prompts["ノア"][-1]) == "88/100"

    def test_people_outdoors_are_told_before_the_storm_and_when_it_breaks(self, prompts: dict[str, list[str]]) -> None:
        """屋外にいる人の【直近の出来事】に、嵐が近い知らせが Day 2 の 4:00、嵐になった知らせが 6:00 に届く。"""
        during = next(prompt for prompt in prompts["リオ"] if _closed(prompt, "難破船の浜"))

        assert "[Day 2 深夜 4:00] 雨に混じる風が、急に強くなってきた。嵐が近い。" in during
        assert "[Day 2 6:00] 嵐になった。" in during

    def test_mountain_is_hidden_from_the_coast_during_the_storm(self, prompts: dict[str, list[str]]) -> None:
        """岩礁海岸から見える遠くの山は、朝と昼には出て、嵐のあいだは昼でも出ない。"""
        in_the_storm = [prompt for prompt in prompts["リオ"] if "天候: 嵐" in prompt]

        assert "切り立った山の影が見える" in prompts["リオ"][1]
        assert in_the_storm
        assert not any("切り立った山の影が見える" in prompt for prompt in in_the_storm)


class TestHighTideAndLaterRain:
    """無人島の満潮が洞窟の通路を 1 度だけ沈めることと、嵐のあとの大雨と晴れがそのたびに知らされることを、本物の run の配線で保証する。"""

    @pytest.fixture(scope="class")
    def prompts(self, tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[str]]:
        island = write_survival_island_without({"noah", "kai"}, tmp_path_factory.mktemp("island_without_starvation"))
        written = island.read_text(encoding="utf-8")
        for before, after in (
            ("hunger: { starvation_damage: 2 }", "hunger: { starvation_damage: null }"),
            ("clear: { clear: 3, heavy_rain: 1 }", "clear: { heavy_rain: 1 }"),
        ):
            assert before in written
            written = written.replace(before, after)
        island.write_text(written, encoding="utf-8")
        return _play(island, rounds=147)

    def test_cave_passage_is_flooded_from_day_three_to_day_four(self, prompts: dict[str, list[str]]) -> None:
        """飢えの痛手を外した島で洞窟の内部にいる人には、入口への通路が Day 3 の 3:00 に海水に沈み、Day 4 の 0:00 に通れるように戻る。"""
        assert _closed_and_reopened(prompts["エイダ"], "洞窟の入口") == ("Day 3 深夜 3:00", "Day 4 深夜 0:00")
        assert _here(prompts["エイダ"][-1]) == "洞窟の入口"

    def test_people_in_the_cave_are_warned_before_the_passage_floods(self, prompts: dict[str, list[str]]) -> None:
        """洞窟にいる人の【直近の出来事】に、沈む 2 時間前の Day 3 の 1:00 に、海水が溜まりはじめた知らせが届く。"""
        flooded = next(prompt for prompt in prompts["エイダ"] if _closed(prompt, "洞窟の入口"))

        assert "[Day 3 深夜 1:00] 岩の下から波の音が近づき" in flooded

    def test_each_downpour_and_each_clearing_is_told_once(self, prompts: dict[str, list[str]]) -> None:
        """晴れたあとに必ず大雨が降る島で、浜にいる人に、嵐が過ぎた・晴れた・大雨になった・晴れた、の知らせが天候の変わり目に 1 つずつ届く。"""
        news = re.compile(r"^- (\[.+?\]) (風が弱まり|雨がやみ|激しい雨が)", re.MULTILINE)
        told = [news.findall(prompt) for prompt in prompts["リオ"]]

        assert all(len(set(seen)) == len(seen) for seen in told)
        assert list(dict.fromkeys(line for seen in told for line in seen)) == [
            ("[Day 2 18:00]", "風が弱まり"),
            ("[Day 3 6:00]", "雨がやみ"),
            ("[Day 3 18:00]", "激しい雨が"),
            ("[Day 4 6:00]", "雨がやみ"),
        ]
