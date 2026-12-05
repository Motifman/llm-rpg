from __future__ import annotations

import hashlib
import re
import threading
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

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"


@final
class _MurmuringWithAReason(ActionChoosingCompletion):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.prompts: list[str] = []

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._lock:
            self.prompts.append(messages[-1]["content"])
            call_id = f"murmur_{len(self.prompts)}"
        return ActionChoosingReply(
            tool_call=ToolCallReply(
                tool_name="speak",
                arguments={"reach": "ふつうの声で話す", "content": "ふむ", "reason": "疲れた"},
                call_id=call_id,
            )
        )


@final
class _Answering(ActionChoosingCompletion):
    def __init__(self, tool_name: str, arguments: dict[str, object]) -> None:
        self._lock = threading.Lock()
        self._tool_name = tool_name
        self._arguments = arguments
        self.prompts: list[str] = []

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        with self._lock:
            self.prompts.append(messages[-1]["content"])
            call_id = f"answer_{len(self.prompts)}"
        return ActionChoosingReply(
            tool_call=ToolCallReply(tool_name=self._tool_name, arguments=self._arguments, call_id=call_id)
        )


def _play_two_rounds(completion: ActionChoosingCompletion) -> None:
    GameWorldPlay(
        scenario_path=_MINE_VILLAGE_V2,
        scenario=load_scenario(_MINE_VILLAGE_V2),
        scenario_hash=hashlib.sha256(_MINE_VILLAGE_V2.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=completion,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=2,
    ).play()


class TestGameWorldPlayWarnsUnusedArguments:
    """GameWorldPlay の run の配線で、行動が取らない引数を添えた行動が通り、使わなかったという警告が本人の次のプロンプトに届くことを保証する (#2456)。"""

    def test_speaking_with_a_reason_is_taken_and_the_warning_reaches_the_next_prompt(self) -> None:
        """廃坑の山村 v2 で、1 巡り目に全員が reason を添えてふつうの声で「ふむ」と言うと、話すは通って 2 巡り目のだれのプロンプトの【直近の出来事】にも、自分が話した行のすぐ後に「「話す」では「reason」を指定できないので、使わなかった。」が並ぶ。"""
        completion = _MurmuringWithAReason()
        GameWorldPlay(
            scenario_path=_MINE_VILLAGE_V2,
            scenario=load_scenario(_MINE_VILLAGE_V2),
            scenario_hash=hashlib.sha256(_MINE_VILLAGE_V2.read_bytes()).hexdigest(),
            settings=GameWorldPlaySettings(),
            writers=GameWorldWriters(
                action_choosing=completion,
                episode_writer=ScriptedEpisodeWriter(),
                backstory_writer=ScriptedBackstoryWriter(),
            ),
            round_limit=2,
        ).play()

        warned = re.compile(
            r"- \[[^\]]+\] \[行動\] あなたは言った: 「ふむ」\n"
            r"  呼び出し: [^\n]*\n"
            r"- \[[^\]]+\] 「話す」では「reason」を指定できないので、使わなかった。\n"
        )
        first_round, second_round = completion.prompts[:4], completion.prompts[4:]
        assert (any(warned.search(p) for p in first_round), len(second_round) > 0) == (False, True)
        assert all(warned.search(prompt) for prompt in second_round)

    def test_details_not_written_as_an_object_is_warned_in_the_next_prompt(self) -> None:
        """廃坑の山村 v2 で、1 巡り目に全員がどこにも無い「古い木箱」を操作し、details を「燃料」とただの文字で書くと、行動は案内を返されて手番がすぐ終わり、2 巡り目のだれのプロンプトの【直近の出来事】にも、自分の行動の行のすぐ後に「details を {名前: 値} の形で書かなかったので、使わなかった。」が並ぶ。Being が世界に渡さなかった引数の警告が、世界の返事に乗って届く (#2459)。"""
        completion = _Answering("interact", {"target": "古い木箱", "how": "開ける", "details": "燃料"})

        _play_two_rounds(completion)

        warned = re.compile(
            r"- \[[^\]]+\] \[行動\][^\n]*\n(?:  [^\n]*\n)*"
            r"- \[[^\]]+\] details を \{名前: 値\} の形で書かなかったので、使わなかった。\n"
        )
        first_round, second_round = completion.prompts[:4], completion.prompts[4:]
        assert (any(warned.search(p) for p in first_round), len(second_round) > 0) == (False, True)
        assert all(warned.search(prompt) for prompt in second_round)

    def test_inline_speech_on_speaking_is_spoken_without_it_and_warned(self) -> None:
        """廃坑の山村 v2 で、1 巡り目に全員が content「ふむ」に添える一言「待て」を書いて話すと、話すは「ふむ」で通り、2 巡り目のだれのプロンプトの【直近の出来事】にも、自分が話した行のすぐ後に「「話す」では「say_inline」を指定できないので、使わなかった。」が並ぶ (#2459)。"""
        completion = _Answering("speak", {"reach": "ふつうの声で話す", "content": "ふむ", "say_inline": "待て"})

        _play_two_rounds(completion)

        warned = re.compile(
            r"- \[[^\]]+\] \[行動\] あなたは言った: 「ふむ」\n"
            r"  呼び出し: [^\n]*\n"
            r"- \[[^\]]+\] 「話す」では「say_inline」を指定できないので、使わなかった。\n"
        )
        first_round, second_round = completion.prompts[:4], completion.prompts[4:]
        assert (any(warned.search(p) for p in first_round), len(second_round) > 0) == (False, True)
        assert all(warned.search(prompt) for prompt in second_round)
