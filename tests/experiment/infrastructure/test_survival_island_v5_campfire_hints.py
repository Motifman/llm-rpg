from __future__ import annotations

import pytest

from tests.support.survival_island_play import (
    CLEAR_ALL_ALONG,
    IslandRun,
    Standing,
    Step,
    do,
    play_island,
    write_arranged_island,
)

_FIRE = "焚き火跡"


class TestCampfireIsNotASignal:
    """拠点の焚き火を狼煙だと思い込んだ人が、試したことの結果から間違いに気付ける文を受け取ることを、本物の run の配線で保証する (#2743)。"""

    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory: pytest.TempPathFactory) -> IslandRun:
        """拠点のカイは流木 1 本と蔓のロープ、火打ち石と枯れ葉を持ち、エイダは流木 1 本を持つ。ノアは高地の泉にいる。"""
        people = {
            "kai": Standing("campsite", ("flint", "driftwood", "dry_leaves", "vine_rope")),
            "ada": Standing("campsite", ("driftwood",)),
            "noah": Standing("highland_spring"),
        }
        island = write_arranged_island(tmp_path_factory.mktemp("campfire"), people, CLEAR_ALL_ALONG)
        plans = {
            "カイ": [do(0, "避難所", "屋根を葺く"), do(0, _FIRE, "焚き火を起こす")],
            "エイダ": [do(2, _FIRE, "焚き火に流木をくべる"), do(3, _FIRE, "焚き火に流木をくべる")],
            "ノア": [Step(0, "explore", {})],
        }
        return play_island(island, plans, rounds=5)

    def test_campsite_scene_says_the_sea_is_out_of_sight(self, run: IslandRun) -> None:
        """拠点にいる人の場面に、ここから海は見えないことが出る。"""
        assert "ここから海は見えない。" in run.scene("カイ", 0)

    def test_lighting_and_feeding_the_campfire_say_the_smoke_does_not_reach_the_sea(self, run: IslandRun) -> None:
        """焚き火を起こした人にも、流木をくべた人にも、煙が沖まで届きそうにないことが届く。"""
        assert (
            len(run.told("カイ", "焚き火が燃えはじめた。煙は岩の陰で低く散って木立を越えず、沖までは届きそうにない。"))
            == 1
        )
        assert (
            len(run.told("エイダ", "焚き火がまた大きくなった。それでも煙は木立の梢で散って、沖までは届きそうにない。"))
            == 1
        )

    def test_refusals_say_the_driftwood_must_be_in_ones_own_hands(self, run: IslandRun) -> None:
        """流木 1 本で屋根を葺こうとすると自分の手に二本要ると断られ、流木の無い人がくべようとすると一本も無いと断られる。"""
        assert len(run.told("カイ", "屋根に渡す流木を、自分の手に二本持っていなかった。")) == 1
        assert len(run.told("エイダ", "くべる流木を、一本も持っていなかった。")) == 1

    def test_path_from_the_spring_says_it_climbs_the_mountain(self, run: IslandRun) -> None:
        """高地の泉の接続先に、高地の岩道が山の上のほうへ登っていくことが出る。"""
        assert "泉の脇から、山の上のほうへ登っていく岩がちな道。" in run.scene("ノア", 0)

    def test_search_that_finds_nothing_says_only_hidden_things_were_sought(self, run: IslandRun) -> None:
        """発見物の無い高地の泉を探すと、隠れた物が見つからなかったと知り、道が無いとは言われない。"""
        assert len(run.told("ノア", "探しても、隠れた物は見つからなかった。")) == 1
