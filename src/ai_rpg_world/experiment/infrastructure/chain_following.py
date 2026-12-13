from __future__ import annotations

import re
import threading
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, final

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.experiment.infrastructure.random_action_choosing import CandidateTable
from ai_rpg_world.game_world.domain.action.offered_action import ActionChoiceKind

_CHAIN_THOUGHT = "決めた手順をたどる"
_WORLD_MAP_HEADING = "【この場所の造り】"
_MAP_LINE = re.compile(r"^  (?P<at>\S+)(?: \([^)]*\))? → (?P<exits>.+)$", re.MULTILINE)
_EXIT_COST = " まで "
_BELONGINGS = "所持アイテム:"
_TRAVEL = ActionChoiceKind.TRAVEL_TO.choice_name
_WAIT = ActionChoiceKind.WAIT.choice_name


@final
@dataclass(frozen=True)
class ArrivedAt:
    place: str

    def met_in(self, user_text: str) -> bool:
        return CandidateTable.read(user_text).here == self.place


@final
@dataclass(frozen=True)
class Holding:
    item: str

    def met_in(self, user_text: str) -> bool:
        # 直近の出来事にも品の名前は出るので、所持アイテムの欄だけを見る
        start = user_text.find(_BELONGINGS)
        if start < 0:
            return False
        listed = []
        for line in user_text[start + len(_BELONGINGS) :].splitlines()[1:]:
            if not line.startswith("  "):
                break
            listed.append(line)
        return any(f'"{self.item}"' in line for line in listed)


@final
@dataclass(frozen=True)
class ChainStep:
    tool: str
    arguments: Mapping[str, Any]
    done_when: ArrivedAt | Holding | None = None


@final
@dataclass(frozen=True)
class ActionChain:
    persona: str
    from_round: int
    steps: tuple[ChainStep, ...]


def _world_map(system_text: str) -> dict[str, list[str]]:
    start = system_text.find(_WORLD_MAP_HEADING)
    if start < 0:
        return {}
    end = system_text.find("\n\n", start)
    block = system_text[start : None if end < 0 else end]
    return {
        line.group("at"): [part.split(_EXIT_COST)[0] for part in line.group("exits").split(" / ")]
        for line in _MAP_LINE.finditer(block)
    }


@final
class WayFinding:
    def __init__(self) -> None:
        self._closed: set[tuple[str, str]] = set()

    def next_place(self, system_text: str, table: CandidateTable, goal: str) -> str:
        # travel_to は隣にしか行けない。造りにある道のうち、居合わせて（通行可）でないと見た道は、通れると見直すまで避ける
        world_map = _world_map(system_text)
        here = table.here
        if here is None:
            return goal
        for neighbour in world_map.get(here, ()):
            if neighbour in table.open_destinations:
                self._closed.discard((here, neighbour))
            else:
                self._closed.add((here, neighbour))
        came_from = self._ways_from(here, world_map)
        if goal not in came_from:
            # よそで見た塞がりは、水が引くなどして開いているかもしれない。行き場が無いまま止まらないよう、見直しに行く
            self._closed = {way for way in self._closed if way[0] == here}
            came_from = self._ways_from(here, world_map)
        if goal not in came_from or goal == here:
            return goal
        step = goal
        while came_from[step] != here:
            step = came_from[step]  # type: ignore[assignment]
        return step

    def _ways_from(self, here: str, world_map: Mapping[str, Sequence[str]]) -> dict[str, str | None]:
        came_from: dict[str, str | None] = {here: None}
        queue = deque([here])
        while queue:
            place = queue.popleft()
            for neighbour in world_map.get(place, ()):
                if neighbour not in came_from and (place, neighbour) not in self._closed:
                    came_from[neighbour] = place
                    queue.append(neighbour)
        return came_from


@dataclass
class _Progress:
    step: int = 0
    way: WayFinding = field(default_factory=WayFinding)


@final
class ChainFollowing(ActionChoosingCompletion):
    def __init__(self, inner: ActionChoosingCompletion, chain: ActionChain, clock: Callable[[], int]) -> None:
        self._inner = inner
        self._chain = chain
        self._clock = clock
        self._lock = threading.Lock()
        self._calls = 0
        self._progress = _Progress()

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        offered = _offered(tools)
        waiting = self._clock() < self._chain.from_round
        if self._chain.persona not in messages[0]["content"] or (waiting and _WAIT not in offered):
            return self._inner.choose_action(messages, tools, reasoning_off=reasoning_off)
        with self._lock:
            self._calls += 1
            name, arguments = (
                (_WAIT, {}) if waiting else self._next_call(messages[0]["content"], messages[-1]["content"], offered)
            )
            call_id = f"chain_{self._calls}"
        return ActionChoosingReply(
            tool_call=ToolCallReply(
                tool_name=name, arguments={**arguments, "inner_thought": _CHAIN_THOUGHT}, call_id=call_id
            )
        )

    def _next_call(self, system_text: str, user_text: str, offered: Sequence[str]) -> tuple[str, dict[str, Any]]:
        steps = self._chain.steps
        progress = self._progress
        while progress.step < len(steps) - 1:
            done_when = steps[progress.step].done_when
            if done_when is None or not done_when.met_in(user_text):
                break
            progress.step += 1
        step = steps[progress.step]
        # 道具が候補に無い手番に選ぶと、断られたのに済んだことになり、手順が先へずれる
        if step.tool not in offered and _WAIT in offered:
            return _WAIT, {}
        if step.done_when is None and progress.step < len(steps) - 1:
            progress.step += 1
        arguments = dict(step.arguments)
        if step.tool == _TRAVEL:
            arguments["destination"] = progress.way.next_place(
                system_text, CandidateTable.read(user_text), str(arguments["destination"])
            )
        return step.tool, arguments


def _offered(tools: Sequence[Mapping[str, Any]]) -> list[str]:
    return [str((tool.get("function") or {}).get("name") or "") for tool in tools]
