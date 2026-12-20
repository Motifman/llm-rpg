from __future__ import annotations

import pytest

from tests.support.survival_island_play import (
    CLEAR_AFTER_THE_STORM,
    RAIN_STARTS_AT_THE_FIRST_SHIP,
    RAIN_STOPS_AT_THE_FIRST_SHIP,
    IslandRun,
    Standing,
    Step,
    do,
    play_island,
    walk,
    write_arranged_island,
)
from tests.support.survival_island_with_fewer_people import SURVIVAL_ISLAND

_PLATFORM = "古い石組みの台"
_KIT = ("flint", *["driftwood"] * 8, *["dry_leaves"] * 4)
_SEEN, _NOTICED, _PASSED_BY = "水平線に、船が一隻見えた", "沖の船が汽笛を鳴らし", "船は島に気付かないまま"
_TOOK, _FOUND_NO_ONE = "山頂に降り、そこにいた人を乗せて去っていった", "人影を見つけられずに去っていった"
_PROMISE, _CAME_BACK = "もう一度迎えに来る", "きのうの船が戻ってきた"
_RESCUED, _STRANDED = "あなたは迎えに拾われ、島を離れた。", "あなたは島に取り残された。"
_ALONE = "風を塞ぐ人がもう一人要りそうだった"
_RAINED_OUT, _BURNED_OUT = "雨に打たれ続け、狼煙が消えた。", "流木が燃え尽き、狼煙が消えた。"
_SUMMIT_FROM_THE_BEACH = ("拠点", "河口", "川の上流", "高地の泉", "山麓", "山道", "山頂")


def _stack(tick: int) -> list[Step]:
    return [do(tick, _PLATFORM, "流木を積む"), do(tick, _PLATFORM, "枯れ葉を敷く")]


def _light(tick: int) -> Step:
    return do(tick, _PLATFORM, "狼煙を上げる")


class TestOnlySomeAreRescuedByTheFirstShip:
    """1 回目の船で一部の人だけが助かったとき、残った人が、翌朝の迎えのことを知り、煙が無くても助かることを、本物の run の配線で保証する。"""

    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory: pytest.TempPathFactory) -> IslandRun:
        people = {"ada": Standing("summit", _KIT), "rio": Standing("summit"), "noah": Standing("shipwreck_beach", _KIT)}
        island = write_arranged_island(tmp_path_factory.mktemp("some"), people, CLEAR_AFTER_THE_STORM)
        plans = {
            "エイダ": [*_stack(118), _light(121), do(130, _PLATFORM, "燃えている火に流木をくべる")],
            "リオ": [],
            "ノア": [*walk(149, *_SUMMIT_FROM_THE_BEACH), *_stack(170), _light(170)],
        }
        return play_island(island, plans, wake_after=3)

    def test_smoke_seen_at_dawn_brings_the_rescue_four_ticks_later(self, run: IslandRun) -> None:
        """Day 3 の 18:30 に上げ、流木を 1 本くべた狼煙は Day 4 の 6:00 にも燃えていて、船が気付き、8:00 に山頂の 2 人が助かる。"""
        for name in ("エイダ", "リオ"):
            assert run.told(name, _SEEN) == run.told(name, _NOTICED) == ["Day 4 6:00"]
            assert run.told(name, _RESCUED) == ["Day 4 8:00"]

    def test_signal_is_seen_from_the_beach_as_a_light_by_night_and_as_smoke_by_day(self, run: IslandRun) -> None:
        """浜にいる人の遠くの眺めに、狼煙は、点火の前には何も無く、夜は火の明かり、朝は煙として出る。"""
        assert "火の明かり" not in run.scene("ノア", 117)
        by_night, by_day = run.scene("ノア", 140), run.scene("ノア", 145)

        assert "山の頂に、火の明かりが見える。" in by_night
        assert "煙" not in by_night
        assert "山の頂から、煙が空へ上がっている。" in by_day
        assert "火の明かり" not in by_day

    def test_promise_to_return_reaches_only_those_left_behind(self, run: IslandRun) -> None:
        """迎えが去るとき、浜に残った人には、人を乗せて去ったことと、明日の昼までに山頂へ来れば迎えに来ることが届き、助かった人にはどちらも届かない。"""
        assert run.told("ノア", _TOOK)[0] == "Day 4 8:00"
        assert run.told("ノア", _PROMISE) == ["Day 4 8:00"]
        for name in ("エイダ", "リオ"):
            assert run.told(name, _TOOK) == run.told(name, _PROMISE) == []

    def test_last_person_is_rescued_the_next_day_without_any_smoke(self, run: IslandRun) -> None:
        """1 人で山頂に着いた人は狼煙を上げられないが、Day 5 の 6:00 に船が戻り、6 時間後の 12:00 に助かり、そこで run が終わる。"""
        assert run.told("ノア", _ALONE)
        assert run.told("ノア", _CAME_BACK) == ["Day 5 6:00"]
        assert run.told("ノア", _SEEN) == ["Day 4 6:00"]
        assert run.told("ノア", _RESCUED) == ["Day 5 12:00"]
        assert run.last_tick == 204


class TestNoSmokeForEitherShip:
    """船が沖にいるあいだに煙が無ければ、2 回目の船も迎えを出さず、Day 5 の 18:00 に取り残されることを、本物の run の配線で保証する。"""

    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory: pytest.TempPathFactory) -> IslandRun:
        people = {"ada": Standing("summit", _KIT), "noah": Standing("summit")}
        island = write_arranged_island(tmp_path_factory.mktemp("no_smoke"), people, CLEAR_AFTER_THE_STORM)
        return play_island(island, {"エイダ": [*_stack(112), _light(120)], "ノア": []}, wake_after=3)

    def test_signal_lit_the_evening_before_burns_out_just_before_the_ship(self, run: IslandRun) -> None:
        """Day 3 の 18:00 に上げ、何もくべない狼煙は、点けた tick を含めて 24 tick 燃え、Day 4 の 5:30 に燃え尽きる。"""
        assert run.told("ノア", _BURNED_OUT) == ["Day 4 深夜 5:30"]

    def test_both_ships_pass_by_and_everyone_is_left_on_the_island(self, run: IslandRun) -> None:
        """どちらの船も 6 tick 沖に見えたあと去り、迎えも、戻るという約束も無く、山頂にいた 2 人は tick 216 に取り残される。"""
        for name in ("エイダ", "ノア"):
            assert run.told(name, _SEEN) == ["Day 4 6:00", "Day 5 6:00"]
            assert run.told(name, _PASSED_BY) == ["Day 4 9:00", "Day 5 9:00"]
            assert run.told(name, _NOTICED) == run.told(name, _PROMISE) == run.told(name, _CAME_BACK) == []
            assert run.told(name, _STRANDED) == ["Day 5 18:00"]
        assert run.last_tick == 216


class TestEveryoneIsRescuedByTheFirstShip:
    """船の朝に雨が降り出しても、気付かれたあとなら迎えが来て、倒れている人も含めて全員が助かればそこで終わることを、本物の run の配線で保証する。"""

    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory: pytest.TempPathFactory) -> IslandRun:
        people = {
            "ada": Standing("summit", _KIT, max_hp=1000),
            "rio": Standing("summit", max_hp=1000),
            "noah": Standing("summit", max_hp=70),
        }
        island = write_arranged_island(
            tmp_path_factory.mktemp("everyone"), people, RAIN_STARTS_AT_THE_FIRST_SHIP, starving=True
        )
        return play_island(island, {"エイダ": [*_stack(132), _light(138)], "リオ": [], "ノア": []}, wake_after=2)

    def test_rain_puts_the_signal_out_after_the_ship_has_noticed_it(self, run: IslandRun) -> None:
        """船が来た 6:00 に大雨が降り出すと、船は煙に気付き、狼煙は弱って見えたあと 7:30 に消える。"""
        assert run.told("エイダ", "激しい雨が降りはじめた")[-1:] == run.told("エイダ", _NOTICED) == ["Day 4 6:00"]
        assert any("雨を浴びて、火が弱っている" in prompt for _, prompt in run.prompts["エイダ"])
        assert run.told("エイダ", _RAINED_OUT) == ["Day 4 7:30"]
        assert "火は付いていない。流木が 3 本、枯れ葉が 2 束積まれている" in run.scene("エイダ", 147)

    def test_person_lying_unconscious_on_the_summit_is_rescued_too(self, run: IslandRun) -> None:
        """飢えて山頂で倒れ、起こされていない人も、立っている人と同じ 8:00 に助かる。"""
        assert '"背筋の伸びた、体格のいい二十代の人" (倒れて動かない)' in run.scene("エイダ", 147)
        for name in ("エイダ", "リオ", "ノア"):
            assert run.told(name, _RESCUED) == ["Day 4 8:00"]

    def test_run_ends_there_and_no_one_hears_of_another_ship(self, run: IslandRun) -> None:
        """全員が助かった tick 148 で run が終わり、戻ってくるという呼びかけも、翌日の船の知らせも誰にも届かない。"""
        assert run.last_tick == 148
        for name in ("エイダ", "リオ", "ノア"):
            assert run.told(name, _PROMISE) == run.told(name, _CAME_BACK) == []
            assert len(run.told(name, _SEEN)) == 1


class TestRainStopsWhenTheFirstShipComes:
    """雨のあいだは狼煙を上げられず、船が沖にいるあいだに雨がやめば間に合うことを、本物の run の配線で保証する。"""

    def test_signal_refused_in_the_rain_is_lit_in_time_once_it_clears(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        """大雨の 4:00 には火が移らず、晴れた 6:00 のあと 7:00 に上げた狼煙に船が気付き、4 tick 後の 9:00 に助かる。"""
        people = {"ada": Standing("summit", _KIT), "noah": Standing("summit")}
        island = write_arranged_island(tmp_path_factory.mktemp("clears"), people, RAIN_STOPS_AT_THE_FIRST_SHIP)

        run = play_island(island, {"エイダ": [*_stack(136), _light(140), _light(146)], "ノア": []})

        assert run.told("エイダ", "雨で枯れ葉が湿り、何度打っても火は移らなかった。") == ["Day 4 深夜 4:00"]
        assert run.told("エイダ", "雨がやみ、空が晴れた")[-1] == "Day 4 6:00"
        assert run.told("エイダ", _NOTICED) == ["Day 4 7:00"]
        assert run.told("エイダ", _RESCUED) == ["Day 4 9:00"]


class TestNoOneWaitsOnTheSummit:
    """迎えが来たときに山頂が無人だった run で、誰も助からず、2 回目の船にも改めて煙が要ることと、付け直した狼煙が前の火を引き継がないことを保証する。"""

    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory: pytest.TempPathFactory) -> IslandRun:
        people = {"ada": Standing("summit", _KIT), "noah": Standing("summit")}
        island = write_arranged_island(tmp_path_factory.mktemp("no_one"), people, RAIN_STARTS_AT_THE_FIRST_SHIP)
        plans = {
            "エイダ": [*_stack(120), _light(122), *walk(140, "崖の見張り台"), *walk(170, "山頂"), _light(184)],
            "ノア": [*walk(140, "崖の見張り台"), *walk(170, "山頂")],
        }
        return play_island(island, plans, wake_after=2)

    def test_helicopter_leaves_without_anyone_and_makes_no_promise(self, run: IslandRun) -> None:
        """煙を見た船のヘリコプターは無人の山頂から去り、見張り台にいる人にそれが届く。人を乗せた知らせも、戻るという呼びかけも無い。"""
        assert run.told("ノア", _FOUND_NO_ONE) == ["Day 4 8:00"]
        assert run.told("ノア", _TOOK) == run.told("ノア", _PROMISE) == run.told("ノア", _CAME_BACK) == []

    def test_relit_signal_burns_anew_and_lasts_four_ticks_of_rain(self, run: IslandRun) -> None:
        """2 tick 雨に打たれて燃え尽きた台に、雨のやんだあと付け直した火は、弱っておらず、次の雨に 4 tick 打たれてから消える。"""
        assert "火は付いていない。流木が 3 本、枯れ葉が 2 束積まれている" in run.scene("エイダ", 180)
        assert "(火が燃え、煙が空へ上がっている)" in run.scene("エイダ", 188)
        assert run.told("エイダ", _RAINED_OUT) == ["Day 5 7:30"]
        assert run.told("エイダ", _BURNED_OUT) == []

    def test_second_ship_needs_smoke_and_rescues_those_who_relit_it(self, run: IslandRun) -> None:
        """2 回目の船は戻ってきた船ではなく新しく現れた船として見え、付け直した煙に気付き、4 tick 後に山頂の 2 人が助かる。"""
        for name in ("エイダ", "ノア"):
            assert run.told(name, _SEEN) == ["Day 4 6:00", "Day 5 6:00"]
            assert run.told(name, _RESCUED) == ["Day 5 8:00"]
        assert run.last_tick == 196


class TestWhoShieldsTheFire:
    """狼煙を上げるとき風を塞ぐ人に、倒れた人も死んだ人も数えないことと、死んだ人がいても run が終わることを、本物の run の配線で保証する。"""

    def test_neither_a_fallen_nor_a_dead_companion_counts(self, tmp_path_factory: pytest.TempPathFactory) -> None:
        """そばの人が倒れているときも、死んだあとも、狼煙は「もう一人要る」と断られ、残った 1 人は取り残されて終わる。"""
        people = {"ada": Standing("summit", _KIT, max_hp=1000), "noah": Standing("summit", max_hp=10)}
        island = write_arranged_island(tmp_path_factory.mktemp("fallen"), people, CLEAR_AFTER_THE_STORM, starving=True)

        run = play_island(island, {"エイダ": [*_stack(110), _light(115), _light(150)], "ノア": []}, wake_after=2)

        assert "倒れて動かない" in run.scene("エイダ", 115)
        assert "倒れて動かない" not in run.scene("エイダ", 150)
        assert len(run.told("エイダ", _ALONE)) == 2
        assert run.told("エイダ", _STRANDED) == ["Day 5 18:00"]
        assert run.told("ノア", _STRANDED) == []
        assert run.last_tick == 216


class TestFromTheShipwreckToTheLastRescue:
    """何も書き換えていない無人島で、浜に流れ着いた 4 人が材料を集めて狼煙を上げ、2 日に分かれて全員が助かるまでを、本物の run の配線で通す。"""

    def test_four_people_gather_light_the_signal_and_leave_the_island(self) -> None:
        """3 人が流木と枯れ葉を山頂へ運んで狼煙を上げ、1 回目の船で助かる。森に残った 1 人は呼びかけを聞いて山頂へ行き、翌日の 12:00 に助かって、tick 204 で run が終わる。"""
        coconut = [do(0, "椰子の木", "落ちた椰子の実を拾う")]
        eat = Step(60, "use_item", {"item": "椰子の実"})
        leaves = [do(0, "積もった枯れ葉", "枯れ葉を集める")]
        wood = [do(0, "流木の山", "流木を拾う")]
        to_the_palms = walk(0, "拠点", "森の入口")
        to_the_summit = walk(0, "深い森", "川の上流", "高地の泉", "山麓", "山道", "山頂")
        carrying = [*wood, *to_the_palms, *coconut, *walk(0, "森の広場"), *leaves, *to_the_summit, eat]
        plans = {
            "リオ": [*carrying, *_stack(62), _light(130), _light(134)],
            "ノア": [*carrying, *_stack(66)],
            "カイ": [*carrying, *_stack(70)],
            "エイダ": [
                *to_the_palms,
                *coconut,
                *coconut,
                eat,
                Step(120, "use_item", {"item": "椰子の実"}),
                *walk(149, "拠点", *_SUMMIT_FROM_THE_BEACH[1:]),
            ],
        }

        run = play_island(SURVIVAL_ISLAND, plans, seed=41, wake_after=3)

        for name in ("リオ", "ノア", "カイ"):
            assert run.told(name, _RESCUED) == ["Day 4 8:00"]
        assert run.told("エイダ", _PROMISE) == ["Day 4 8:00"]
        assert run.told("エイダ", _RESCUED) == ["Day 5 12:00"]
        assert run.last_tick == 204
