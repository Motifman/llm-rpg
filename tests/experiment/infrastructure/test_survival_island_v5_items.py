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

_ISLAND = Path(__file__).parents[3] / "data" / "scenarios" / "survival_island_v5_coop.yaml"
_Step = tuple[str, dict[str, Any]]


def _go(*destinations: str) -> list[_Step]:
    return [("travel_to", {"destination": destination}) for destination in destinations]


def _do(target: str, how: str, **details: str) -> list[_Step]:
    return [("interact", {"target": target, "how": how, **({"details": details} if details else {})})]


_MAKE_TORCH = "枯れ葉の束を巻いて火を付け、たいまつにする"
_PLANS: Mapping[str, list[_Step]] = {
    "カイ": [
        *_do("難破船の船倉", "船倉を漁る"),
        *_do("波が運んだ漂着物", "漂着物を漁る"),
        *_do("流木の山", "流木を拾う"),
        *_do("流木の山", "流木を拾う"),
        *_go("拠点"),
        *_do("加工用の丸太", "釣竿を削り出す"),
        *_go("森の入口", "森の広場"),
        *_do("積もった枯れ葉", "枯れ葉を集める"),
        *_go("ベリーの茂み", "森の小川"),
        *_do("小川の淀み", "小川で釣りをする"),
        *_go("ベリーの茂み", "森の広場", "森の入口", "拠点"),
        *_do("焚き火跡", "焚き火を起こす"),
        *_do("焚き火跡", "魚を焼く"),
        *_go("難破船の浜", "岩礁海岸"),
    ],
    "リオ": [
        *_do("流木の山", "流木を拾う"),
        *_go("拠点", "森の入口", "森の広場"),
        *_do("積もった枯れ葉", "枯れ葉を集める"),
        *_go("深い森", "川の上流", "高地の泉", "山麓", "洞窟の入口"),
        *_do("流木", _MAKE_TORCH),
        ("hold_item", {"item": "たいまつ"}),
        *_go("洞窟の内部"),
        *_do("古い宝箱", "宝箱を開ける"),
    ],
    "ノア": _go("拠点", "河口", "川の上流", "高地の泉", "山麓", "洞窟の入口", "洞窟の内部"),
    "エイダ": [
        *_go("拠点"),
        *_do("板切れの掲示", "板切れに書き残す", body="水は河口で汲める"),
        *_go("難破船の浜", "岩礁海岸", "難破船の浜"),
    ],
}


@final
class _FollowingPlans(ActionChoosingCompletion):
    """1 人ずつ決めた行動を順に 1 度だけ選び、終わったら待つ。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._steps_taken = dict.fromkeys(_PLANS, 0)
        self.prompts: dict[str, list[str]] = {name: [] for name in _PLANS}

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        (name,) = [name for name in _PLANS if f"あなたは{name}" in messages[0]["content"]]
        with self._lock:
            self.prompts[name].append(messages[-1]["content"])
            taken = self._steps_taken[name]
            self._steps_taken[name] += 1
        tool, arguments = _PLANS[name][taken] if taken < len(_PLANS[name]) else ("wait", {})
        return ActionChoosingReply(tool_call=ToolCallReply(tool_name=tool, arguments=arguments, call_id="call"))


def _at(prompts: list[str], spot: str) -> list[str]:
    return [prompt for prompt in prompts if re.search(rf"^現在地: {spot}", prompt, re.MULTILINE)]


@pytest.fixture(scope="module")
def prompts() -> dict[str, list[str]]:
    choosing = _FollowingPlans()
    GameWorldPlay(
        scenario_path=_ISLAND,
        scenario=load_scenario(_ISLAND),
        scenario_hash=hashlib.sha256(_ISLAND.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(random_seed=42),
        writers=GameWorldWriters(
            action_choosing=choosing,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=78,
    ).play()
    return choosing.prompts


class TestFishing:
    """材料を集めて釣竿を作り、釣った魚を焼くまでの筋道が、本物の run の配線で最後まで通ることを保証する。"""

    @pytest.mark.parametrize(
        "result",
        [
            "流木を削り、ほぐした蔓を糸の代わりに結びつけて、釣竿を作り上げた。",
            "竿に魚が掛かった。引き上げて岸に上げた。",
            "焚き火が燃えはじめた。",
            "魚を焚き火で香ばしく焼き上げた。",
        ],
    )
    def test_gathered_materials_lead_to_a_grilled_fish(self, prompts: dict[str, list[str]], result: str) -> None:
        """浜の刃物と流木、手持ちの蔓のロープ、森の枯れ葉を集めた人は、釣竿を作り、小川で魚を釣り、焚き火を起こして焼ける。"""
        assert any(result in prompt for prompt in prompts["カイ"])

    def test_fish_show_in_the_sea_only_by_daylight_and_outside_the_storm(self, prompts: dict[str, list[str]]) -> None:
        """沖の釣り場の魚影は、朝に岩礁へ来た人には見え、夜から嵐のあいだ岩礁にいる人には、釣れないときと同じ理由で見えない。"""
        in_the_morning = _at(prompts["エイダ"], "岩礁海岸")[0]
        at_night_and_in_the_storm = _at(prompts["カイ"], "岩礁海岸")

        assert "深い所に大きな魚影が見える" in in_the_morning
        assert any("水面は暗く、水の中は見えない" in prompt for prompt in at_night_and_in_the_storm)
        assert any("波が高く、水の中は見えない" in prompt for prompt in at_night_and_in_the_storm)
        assert not any("深い所に大きな魚影が見える" in prompt for prompt in at_night_and_in_the_storm)


class TestTorchInTheCave:
    """洞窟の内部にある物が、灯りの有無で見えたり見えなかったりすることを、本物の run の配線で保証する。"""

    def test_person_without_a_light_does_not_see_the_chest(self, prompts: dict[str, list[str]]) -> None:
        """灯りを持たずに洞窟の内部へ着いた人の最初の場面には、宝箱も壁画も出ない。"""
        arrived = _at(prompts["ノア"], "洞窟の内部")[0]

        assert "古い宝箱" not in arrived
        assert "古い壁画" not in arrived

    def test_torch_shows_the_chest_and_lets_it_be_opened(self, prompts: dict[str, list[str]]) -> None:
        """流木と枯れ葉と火打ち石で作ったたいまつを手に持って入った人には、宝箱と壁画が見え、宝箱を開けて中の物を取り出せる。"""
        inside = _at(prompts["リオ"], "洞窟の内部")

        assert "古い宝箱" in inside[0]
        assert "古い壁画" in inside[0]
        assert any("宝箱から、古びた釣竿と" in prompt for prompt in inside)


class TestTracesLeftForOthers:
    """仲間が書いた言葉と嵐の跡が、あとからその場所にいる人に見えることを、本物の run の配線で保証する。"""

    def test_note_on_the_board_is_read_by_someone_who_comes_later(self, prompts: dict[str, list[str]]) -> None:
        """拠点の板切れに書かれた言葉は、あとから拠点へ戻った別の人の場面に出る。"""
        assert "書き置き: 水は河口で汲める" in _at(prompts["カイ"], "拠点")[-1]

    def test_storm_leaves_driftwood_on_the_beach_only_after_it_passes(self, prompts: dict[str, list[str]]) -> None:
        """嵐が打ち上げた流木は、嵐が過ぎた知らせが届くまで浜の場面に出ず、知らせが届いたときから出る。"""
        on_the_beach = _at(prompts["エイダ"], "難破船の浜")
        passed = next(i for i, prompt in enumerate(on_the_beach) if "[Day 2 18:00] 風が弱まり" in prompt)

        assert not any("嵐が打ち上げた流木" in prompt for prompt in on_the_beach[:passed])
        assert "嵐が打ち上げた流木" in on_the_beach[passed]
