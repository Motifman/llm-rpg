"""無人島のシナリオを、人の居場所・持ち物・天候を決めて写し、決めた時刻に決めた行動をする台本で最後まで回す。"""

from __future__ import annotations

import hashlib
import re
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, final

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
from tests.support.survival_island_with_fewer_people import write_survival_island_without

_TICKS_PER_DAY = 48
_STARTS_AT = 12
_PEOPLE = {"ada": "エイダ", "noah": "ノア", "rio": "リオ", "kai": "カイ"}

CLEAR_AFTER_THE_STORM = ("cloudy", "{ clear: 1 }")
CLEAR_ALL_ALONG = ("clear", "{ clear: 1 }")
RAINS_EVERY_OTHER_HALF_DAY = ("clear", "{ heavy_rain: 1 }")
CLEARS_EVERY_OTHER_HALF_DAY = ("heavy_rain", "{ heavy_rain: 1 }")

_SHIPS_AND_DEADLINE = re.compile(r"^  (?:ship\d_\w+|hope_runs_out):\n(?:    .*\n)+", re.MULTILINE)


@final
@dataclass(frozen=True)
class Step:
    """``tick`` になるまで待ってから選ぶ行動。"""

    tick: int
    tool: str
    arguments: Mapping[str, Any]


def do(tick: int, target: str, how: str, **details: str) -> Step:
    return Step(tick, "interact", {"target": target, "how": how, **({"details": details} if details else {})})


def walk(tick: int, *destinations: str) -> list[Step]:
    return [Step(tick, "travel_to", {"destination": destination}) for destination in destinations]


@final
@dataclass(frozen=True)
class Standing:
    """写しの中で、その人が始まりにいる場所と、持っている物。``max_hp`` を小さくすると、少しの痛手で倒れる。"""

    spot: str
    carrying: tuple[str, ...] = ()
    max_hp: int = 100


def write_arranged_island(
    folder: Path, people: Mapping[str, Standing], weather: tuple[str, str], *, days_before_the_ships: int = 3
) -> Path:
    """``days_before_the_ships`` を 3 より小さくすると、2 回の船と取り残しの時刻だけが、そのぶんまるごと早まる。待つだけの日を省き、試験を短くする。"""
    island = write_survival_island_without(_PEOPLE.keys() - people.keys(), folder)
    written = island.read_text(encoding="utf-8")
    first_weather, after_clear = weather
    replacements = [
        ("    initial: cloudy\n", f"    initial: {first_weather}\n"),
        ("clear: { clear: 3, heavy_rain: 1 }", f"clear: {after_clear}"),
        ("starvation_damage: 2", "starvation_damage: null"),
    ]
    for before, after in replacements:
        assert written.count(before) == 1, before
        written = written.replace(before, after)
    earlier = (3 - days_before_the_ships) * _TICKS_PER_DAY
    written, moved = _SHIPS_AND_DEADLINE.subn(
        lambda happening: re.sub(
            r"tick_at_least: (\d+)", lambda tick: f"tick_at_least: {int(tick.group(1)) - earlier}", happening.group()
        ),
        written,
    )
    assert moved == 13, moved
    for person, standing in people.items():
        written, arranged = re.subn(
            rf"(  {person}:\n    appearance: .*\n)    spawn_spot: .*\n    initial_items: .*\n",
            rf"\g<1>    spawn_spot: {standing.spot}\n"
            rf"    initial_items: [{', '.join(standing.carrying)}]\n    max_hp: {standing.max_hp}\n",
            written,
        )
        assert arranged == 1, person
    island.write_text(written, encoding="utf-8")
    return island


def _tick_of(prompt: str) -> int:
    found = re.search(r"^現在時刻: Day (\d+) (?:\S+ )?(\d+):(\d+)", prompt, re.MULTILINE)
    assert found is not None
    day, hour, minute = (int(number) for number in found.groups())
    return (day - 1) * _TICKS_PER_DAY + hour * 2 + minute // 30 - _STARTS_AT


@final
class _ActingAtTheirTimes(ActionChoosingCompletion):
    def __init__(self, plans: Mapping[str, Sequence[Step]]) -> None:
        self._lock = threading.Lock()
        self._left = {name: list(steps) for name, steps in plans.items()}
        self.prompts: dict[str, list[tuple[int, str]]] = {name: [] for name in plans}
        self.system_prompts: dict[str, str] = {}

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        (name,) = [name for name in self._left if f"あなたは{name}" in messages[0]["content"]]
        prompt = messages[-1]["content"]
        now = _tick_of(prompt)
        with self._lock:
            self.prompts[name].append((now, prompt))
            self.system_prompts[name] = messages[0]["content"]
            due = bool(self._left[name]) and self._left[name][0].tick <= now
            step = self._left[name].pop(0) if due else Step(now, "wait", {})
        return ActionChoosingReply(
            tool_call=ToolCallReply(tool_name=step.tool, arguments=dict(step.arguments), call_id="call")
        )


@final
@dataclass(frozen=True)
class IslandRun:
    last_tick: int
    prompts: Mapping[str, Sequence[tuple[int, str]]]
    system_prompts: Mapping[str, str]
    lived: Mapping[str, str]
    """その人の記憶に入った出来事の全文。世界を離れたあとのプロンプトは無いので、結末の知らせはここで見る。"""

    def told(self, name: str, text: str) -> list[str]:
        """``text`` を含む出来事が、その人に届いた時刻。"""
        line = re.compile(rf"\[(Day [^\]]+)\] .*{re.escape(text)}")
        return list(dict.fromkeys(line.findall(self.lived[name])))

    def scene(self, name: str, tick: int) -> str:
        """``tick`` か、そのあとに初めて選んだときに見えていた【現在地と周囲】から下。"""
        prompt = next(prompt for now, prompt in self.prompts[name] if now >= tick)
        return prompt[prompt.index("【現在地と周囲】") :]

    def body(self, name: str, line: str, tick: int) -> int:
        """``scene`` の【身体の状態】にある HP・空腹・疲労の数。"""
        found = re.search(rf"^  {line}: .*?（(\d+)/", self.scene(name, tick), re.MULTILINE)
        assert found is not None
        return int(found.group(1))

    def offered(self, name: str, tick: int) -> Mapping[str, str]:
        """``scene`` の【選べる操作】の、相手から操作の並びへの対応。"""
        return dict(re.findall(r'^"([^"]+)": (.+)$', self.scene(name, tick), re.MULTILINE))


def play_island(
    island: Path, plans: Mapping[str, Sequence[Step]], *, rounds: int = 220, seed: int = 42, wake_after: int = 1
) -> IslandRun:
    """``wake_after`` は、待っている人が何巡りごとに選び直すか。大きいほど速く回るが、決めた時刻からそのぶん遅れる。"""
    choosing = _ActingAtTheirTimes(plans)
    episodes = ScriptedEpisodeWriter()
    result = GameWorldPlay(
        scenario_path=island,
        scenario=load_scenario(island),
        scenario_hash=hashlib.sha256(island.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(random_seed=seed, wake_waiting_after_rounds=wake_after),
        writers=GameWorldWriters(
            action_choosing=choosing, episode_writer=episodes, backstory_writer=ScriptedBackstoryWriter()
        ),
        round_limit=rounds,
    ).play()
    lived = {
        name: "\n".join(events for persona, events in episodes.written if f"あなたは{name}" in persona)
        for name in plans
    }
    return IslandRun(result.last_tick.value, choosing.prompts, choosing.system_prompts, lived)
