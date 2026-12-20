from __future__ import annotations

import pytest

from tests.support.survival_island_play import (
    CLEAR_AFTER_THE_STORM,
    IslandRun,
    Standing,
    do,
    play_island,
    write_arranged_island,
)

_IN_THE_STORM = ("storm", "{ clear: 1 }")


class TestCampfire:
    """拠点の焚き火が、嵐の雨では消えず、くべた流木の分だけ燃えて尽きることを、本物の run の配線で保証する。"""

    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory: pytest.TempPathFactory) -> IslandRun:
        people = {"ada": Standing("campsite", ("flint", *["driftwood"] * 4, *["dry_leaves"] * 2, "raw_fish"))}
        island = write_arranged_island(tmp_path_factory.mktemp("campfire"), people, _IN_THE_STORM)
        pit = "焚き火跡"
        plan = [
            do(0, pit, "焚き火を起こす"),
            do(2, pit, "焚き火に流木をくべる"),
            do(26, pit, "焚き火に流木をくべる"),
            do(28, pit, "焚き火を起こす"),
            do(30, pit, "魚を焼く"),
        ]
        return play_island(island, {"エイダ": plan}, rounds=45)

    def test_fire_burns_through_the_storm_as_long_as_its_wood_lasts(self, run: IslandRun) -> None:
        """嵐の朝 6:00 に起こして 1 本くべた焚き火は、起こした tick を含めて 24 tick 燃え、17:30 に燃え尽きる。燃え尽きる前には火が小さくなって見える。"""
        assert "(火が燃えている)" in run.scene("エイダ", 12)
        assert "(火が小さくなり、燃え尽きかけている)" in run.scene("エイダ", 20)
        assert run.told("エイダ", "流木が燃え尽き、焚き火が消えた。")[0] == "Day 1 17:30"
        assert "(火は消えている)" in run.scene("エイダ", 26)

    def test_wood_can_be_added_only_to_a_burning_fire(self, run: IslandRun) -> None:
        """燃え尽きたあとに流木をくべると断られ、枯れ葉でもう一度起こせば魚を焼ける。"""
        assert run.told("エイダ", "焚き火は燃えていなかった。") == ["Day 1 19:00"]
        assert run.told("エイダ", "魚を焚き火で香ばしく焼き上げた。") == ["Day 1 21:30"]

    def test_relit_fire_starts_with_one_piece_of_wood(self, run: IslandRun) -> None:
        """起こし直した焚き火は、前の火の残りを引き継がず、12 tick で燃え尽きる。"""
        assert run.told("エイダ", "流木が燃え尽き、焚き火が消えた。")[1:] == ["Day 2 深夜 2:00"]


class TestFallenLeaves:
    """森の広場の枯れ葉が、付け直しの分まで集まる量で戻ることを、本物の run の配線で保証する。"""

    def test_three_bundles_lie_there_and_one_returns_every_half_night(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        """始まりに 3 束まで集められ、4 束めは断られ、12 tick たつと 1 束だけまた集められる。"""
        island = write_arranged_island(
            tmp_path_factory.mktemp("leaves"), {"ada": Standing("forest_clearing")}, CLEAR_AFTER_THE_STORM
        )
        gather = [do(tick, "積もった枯れ葉", "枯れ葉を集める") for tick in (0, 1, 2, 3, 13, 14)]

        run = play_island(island, {"エイダ": gather}, rounds=20)

        assert len(run.told("エイダ", "両手いっぱいに乾いた枯れ葉を集めて束にした。")) == 4
        assert len(run.told("エイダ", "乾いた枯れ葉はもう集めてしまっていた。")) == 2
