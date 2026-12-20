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


_PLANS_IN_THE_DARK: Mapping[str, list[_Step]] = {
    "カイ": [
        *_do("波が運んだ漂着物", "漂着物を漁る"),
        *_do("流木の山", "流木を拾う"),
        *_go("拠点", "森の入口", "森の広場"),
        *_do("積もった枯れ葉", "枯れ葉を集める"),
        *_go("ベリーの茂み", "森の小川"),
        *[("wait", {})] * 5,
        ("explore", {}),
        *_do("流木", _MAKE_TORCH),
        ("hold_item", {"item": "たいまつ"}),
        ("explore", {}),
    ],
    "リオ": [
        *_do("流木の山", "流木を拾う"),
        *_go("拠点", "森の入口", "森の広場"),
        *_do("積もった枯れ葉", "枯れ葉を集める"),
        *_go("深い森", "川の上流", "高地の泉", "山麓", "洞窟の入口", "洞窟の内部"),
        *_do("流木", _MAKE_TORCH),
    ],
    "ノア": _PLANS["ノア"],
    "エイダ": [],
}


@final
class _FollowingPlans(ActionChoosingCompletion):
    """1 人ずつ決めた行動を順に 1 度だけ選び、終わったら待つ。"""

    def __init__(self, plans: Mapping[str, list[_Step]]) -> None:
        self._lock = threading.Lock()
        self._plans = plans
        self._steps_taken = dict.fromkeys(plans, 0)
        self.prompts: dict[str, list[str]] = {name: [] for name in plans}

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        (name,) = [name for name in self._plans if f"あなたは{name}" in messages[0]["content"]]
        with self._lock:
            self.prompts[name].append(messages[-1]["content"])
            taken = self._steps_taken[name]
            self._steps_taken[name] += 1
        tool, arguments = self._plans[name][taken] if taken < len(self._plans[name]) else ("wait", {})
        return ActionChoosingReply(tool_call=ToolCallReply(tool_name=tool, arguments=arguments, call_id="call"))


def _at(prompts: list[str], spot: str) -> list[str]:
    return [prompt for prompt in prompts if re.search(rf"^現在地: {spot}", prompt, re.MULTILINE)]


def _play(plans: Mapping[str, list[_Step]], rounds: int, island: Path = SURVIVAL_ISLAND) -> dict[str, list[str]]:
    choosing = _FollowingPlans(plans)
    GameWorldPlay(
        scenario_path=island,
        scenario=load_scenario(island),
        scenario_hash=hashlib.sha256(island.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(random_seed=42),
        writers=GameWorldWriters(
            action_choosing=choosing,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=rounds,
    ).play()
    return choosing.prompts


@pytest.fixture(scope="module")
def prompts(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[str]]:
    """カイとエイダだけの島で、嵐が過ぎるまで回した run のプロンプト。"""
    island = write_survival_island_without({"noah", "rio"}, tmp_path_factory.mktemp("kai_and_ada"))
    return _play(_PLANS, rounds=78, island=island)


@pytest.fixture(scope="module")
def cave_prompts(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[str]]:
    """ノアとリオだけの島で、2 人が洞窟の内部に着くまで回した run のプロンプト。"""
    island = write_survival_island_without({"kai", "ada"}, tmp_path_factory.mktemp("noah_and_rio"))
    return _play(_PLANS, rounds=40, island=island)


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

    def test_person_without_a_light_does_not_see_the_chest(self, cave_prompts: dict[str, list[str]]) -> None:
        """灯りを持たずに洞窟の内部へ着いた人の最初の場面には、宝箱も壁画も出ない。"""
        arrived = _at(cave_prompts["ノア"], "洞窟の内部")[0]

        assert "古い宝箱" not in arrived
        assert "古い壁画" not in arrived

    def test_torch_shows_the_chest_and_lets_it_be_opened(self, cave_prompts: dict[str, list[str]]) -> None:
        """流木と枯れ葉と火打ち石で作ったたいまつを手に持って入った人には、宝箱と壁画が見え、宝箱を開けて中の物を取り出せる。"""
        inside = _at(cave_prompts["リオ"], "洞窟の内部")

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


class TestInTheDark:
    """灯りの無い暗がりで、見えないはずの物が見つからず、火が灯ったことは伝わることを、本物の run の配線で保証する。"""

    @pytest.fixture(scope="class")
    def in_the_dark(self) -> dict[str, list[str]]:
        return _play(_PLANS_IN_THE_DARK, rounds=48)

    def test_rock_pool_is_found_at_night_only_with_a_light(self, in_the_dark: dict[str, list[str]]) -> None:
        """夜の小川を灯り無しで探しても水溜まりは見つからず、同じ夜にたいまつを持って探すと見つかる。"""
        found = "岩のくぼみに澄んだ水が溜まっているのを見つけ"
        searching = [prompt for prompt in in_the_dark["カイ"] if "explore(" in prompt]
        torch_lit = next(i for i, prompt in enumerate(searching) if "たいまつを手に入れた。" in prompt)

        assert "時刻帯: 夜 (暗い)" in searching[0]
        assert torch_lit > 0
        assert not any(found in prompt for prompt in searching[:torch_lit])
        assert any(found in prompt for prompt in searching[torch_lit:])

    def test_lighting_a_torch_is_noticed_in_a_pitch_dark_cave(self, in_the_dark: dict[str, list[str]]) -> None:
        """真っ暗な洞窟の内部で 1 人がたいまつに火を付けると、そばの人に、火が灯ったことが誰かは分からない文で届く。"""
        assert any("暗がりに、ぽっと火が灯った。" in prompt for prompt in in_the_dark["ノア"])
