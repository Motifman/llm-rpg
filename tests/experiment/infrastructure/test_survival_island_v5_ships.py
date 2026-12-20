from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

import pytest

from tests.support.survival_island_play import (
    CLEAR_ALL_ALONG,
    CLEARS_EVERY_OTHER_HALF_DAY,
    RAINS_EVERY_OTHER_HALF_DAY,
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
_LIT, _POISONED = "流木に火が回り、煙が空へ上がった。", "軸の赤みがかったキノコ"
_PASSING, _COMING = "沖を、船が一隻ゆっくりと横切っている。", "島の近くの沖に、船が一隻いる。"


def _island_whose_ships_come_on_day_two_and_three(
    folder: Path, people: Mapping[str, Standing], weather: tuple[str, str]
) -> Path:
    return write_arranged_island(folder, people, weather, days_before_the_ships=1)


def _stack(tick: int) -> list[Step]:
    return [do(tick, _PLATFORM, "流木を積む"), do(tick, _PLATFORM, "枯れ葉を敷く")]


def _light(tick: int) -> Step:
    return do(tick, _PLATFORM, "狼煙を上げる")


class TestOnlySomeAreRescuedByTheFirstShip:
    """1 回目の船で一部の人だけが助かったとき、残った人が、翌朝の迎えのことを知り、煙が無くても助かることを、本物の run の配線で保証する。船は 2 日早く、Day 2 と Day 3 に来る。"""

    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory: pytest.TempPathFactory) -> IslandRun:
        people = {"ada": Standing("summit", _KIT), "rio": Standing("summit"), "noah": Standing("shipwreck_beach", _KIT)}
        island = _island_whose_ships_come_on_day_two_and_three(tmp_path_factory.mktemp("some"), people, CLEAR_ALL_ALONG)
        plans = {
            "エイダ": [*_stack(20), _light(25), do(32, _PLATFORM, "燃えている火に流木をくべる")],
            "リオ": [],
            "ノア": [*walk(53, *_SUMMIT_FROM_THE_BEACH), *_stack(70), _light(70)],
        }
        return play_island(island, plans, wake_after=2)

    def test_smoke_seen_at_dawn_brings_the_rescue_four_ticks_later(self, run: IslandRun) -> None:
        """前の晩に上げ、流木を 1 本くべた狼煙は Day 2 の 6:00 にも燃えていて、船が気付き、8:00 に山頂の 2 人が助かる。"""
        for name in ("エイダ", "リオ"):
            assert run.told(name, _SEEN) == run.told(name, _NOTICED) == ["Day 2 6:00"]
            assert run.told(name, _RESCUED) == ["Day 2 8:00"]

    def test_signal_is_seen_from_the_beach_as_a_light_by_night_and_as_smoke_by_day(self, run: IslandRun) -> None:
        """浜にいる人の遠くの眺めに、狼煙は、点火の前には何も無く、夜は火の明かり、朝は煙として出る。"""
        assert "火の明かり" not in run.scene("ノア", 18)
        by_night, by_day = run.scene("ノア", 42), run.scene("ノア", 48)

        assert "山の頂に、火の明かりが見える。" in by_night
        assert "煙" not in by_night
        assert "山の頂から、煙が空へ上がっている。" in by_day
        assert "火の明かり" not in by_day

    def test_promise_to_return_reaches_only_those_left_behind(self, run: IslandRun) -> None:
        """迎えが去るとき、浜に残った人には、人を乗せて去ったことと、明日の昼までに山頂へ来れば迎えに来ることが届き、助かった人にはどちらも届かない。"""
        assert run.told("ノア", _TOOK)[0] == "Day 2 8:00"
        assert run.told("ノア", _PROMISE) == ["Day 2 8:00"]
        for name in ("エイダ", "リオ"):
            assert run.told(name, _TOOK) == run.told(name, _PROMISE) == []

    def test_last_person_is_rescued_the_next_day_without_any_smoke(self, run: IslandRun) -> None:
        """1 人で山頂に着いた人は狼煙を上げられないが、Day 3 の 6:00 に船が戻り、6 時間後の 12:00 に助かり、そこで run が終わる。"""
        assert run.told("ノア", _ALONE)
        assert run.told("ノア", _CAME_BACK) == ["Day 3 6:00"]
        assert run.told("ノア", _SEEN) == ["Day 2 6:00"]
        assert run.told("ノア", _RESCUED) == ["Day 3 12:00"]
        assert run.last_tick == 108

    def test_ship_that_came_for_people_stays_in_view_until_they_are_taken(self, run: IslandRun) -> None:
        """煙に気付いた船は迎えが済むまで浜から見え、迎えのあとは見えず、翌日に戻った船も、迎えを待つあいだ山頂から見える。"""
        assert _COMING in run.scene("ノア", 49)
        assert not any(_COMING in prompt for tick, prompt in run.prompts["ノア"] if 52 <= tick < 96)
        assert _COMING in run.scene("ノア", 100)
        assert not any(_PASSING in prompt for _, prompt in run.prompts["ノア"])


class TestShipInView:
    """船が沖にいるあいだだけ、海の見える場所の眺めに船が出ることを、本物の run の配線で保証する。"""

    def test_ship_is_in_view_from_every_shore_until_it_leaves(self, tmp_path_factory: pytest.TempPathFactory) -> None:
        """船が来る前は誰にも見えず、来ているあいだは、干潟・入江・岩礁・見張り台の人にも、船が現れたあとに山頂へ着き、知らせを受け取っていない人にも見え、去ったあとは見えない。"""
        people = {
            "ada": Standing("hidden_cove"),
            "rio": Standing("rocky_shore"),
            "noah": Standing("cliff_lookout"),
            "kai": Standing("mountain_path"),
        }
        island = _island_whose_ships_come_on_day_two_and_three(tmp_path_factory.mktemp("view"), people, CLEAR_ALL_ALONG)
        plans = {"エイダ": walk(49, "干潟"), "リオ": [], "ノア": [], "カイ": walk(47, "山頂")}

        run = play_island(island, plans, rounds=58)

        seen_from = {
            place
            for prompts in run.prompts.values()
            for _, prompt in prompts
            if _PASSING in prompt
            for place in re.findall(r"^現在地: (\S+)", prompt, re.MULTILINE)
        }
        assert seen_from == {"干潟", "隠し入江", "岩礁海岸", "崖の見張り台", "山頂"}
        assert run.told("カイ", _SEEN) == []
        for prompts in run.prompts.values():
            assert not any(_PASSING in prompt for tick, prompt in prompts if not 48 <= tick < 54)
            assert prompts[-1][0] >= 54


class TestNoSmokeForEitherShip:
    """船が沖にいるあいだに煙が無ければ、2 回目の船も迎えを出さず、Day 3 の 18:00 に取り残されることを、本物の run の配線で保証する。船は 2 日早く来る。"""

    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory: pytest.TempPathFactory) -> IslandRun:
        kit = ("flint", *["driftwood"] * 9, *["dry_leaves"] * 6)
        people = {"ada": Standing("summit", kit), "noah": Standing("summit")}
        island = _island_whose_ships_come_on_day_two_and_three(
            tmp_path_factory.mktemp("no_smoke"), people, CLEAR_ALL_ALONG
        )
        plans = {"エイダ": [*_stack(18), _light(22), *_stack(24), _light(56), _light(104)], "ノア": []}
        return play_island(island, plans, wake_after=2)

    def test_signal_lit_the_evening_before_burns_out_just_before_the_ship(self, run: IslandRun) -> None:
        """Day 1 の 17:00 に上げ、何もくべない狼煙は、点けた tick を含めて 24 tick 燃え、Day 2 の 4:30 に燃え尽きる。"""
        assert run.told("エイダ", _LIT)[0] == "Day 1 17:00"
        assert run.told("ノア", _BURNED_OUT)[0] == "Day 2 深夜 4:30"

    def test_both_ships_pass_by_and_everyone_is_left_on_the_island(self, run: IslandRun) -> None:
        """どちらの船も 6 tick 沖に見えたあと去り、迎えも、戻るという約束も無く、山頂にいた 2 人は、去った船のあと 18 tick で取り残される。"""
        for name in ("エイダ", "ノア"):
            assert run.told(name, _SEEN) == ["Day 2 6:00", "Day 3 6:00"]
            assert run.told(name, _PASSED_BY) == ["Day 2 9:00", "Day 3 9:00"]
            assert run.told(name, _PROMISE) == run.told(name, _CAME_BACK) == []
            assert run.told(name, _STRANDED) == ["Day 3 18:00"]
        assert run.last_tick == 120

    def test_smoke_raised_after_a_ship_has_left_is_not_noticed(self, run: IslandRun) -> None:
        """1 回目と 2 回目の船が去った 9:00 のあとにそれぞれ狼煙を上げても、船は気付かず、迎えも来ない。"""
        assert run.told("エイダ", _LIT)[1:] == ["Day 2 10:30", "Day 3 10:30"]
        assert run.told("ノア", _NOTICED) == run.told("ノア", _TOOK) == run.told("ノア", _FOUND_NO_ONE) == []

    def test_each_ship_is_in_view_only_until_it_leaves(self, run: IslandRun) -> None:
        """山頂の眺めに船が出るのは、1 回目と 2 回目の船が沖にいる 6:00 から 9:00 の前までだけ。"""
        in_view = {tick for prompts in run.prompts.values() for tick, prompt in prompts if _PASSING in prompt}

        assert min(in_view) == 48
        assert max(in_view) < 102
        assert not any(54 <= tick < 96 for tick in in_view)
        assert 96 in in_view
        assert run.prompts["ノア"][-1][0] >= 102


class TestEveryoneIsRescuedByTheFirstShip:
    """船の朝に雨が降り出しても、気付かれたあとなら迎えが来て、倒れている人も含めて全員が助かればそこで終わることを、本物の run の配線で保証する。船は 2 日早く来る。"""

    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory: pytest.TempPathFactory) -> IslandRun:
        people = {
            "ada": Standing("summit", _KIT),
            "rio": Standing("summit"),
            "noah": Standing("summit", ("reddish_stemmed_mushroom",), max_hp=10),
        }
        island = _island_whose_ships_come_on_day_two_and_three(
            tmp_path_factory.mktemp("everyone"), people, CLEARS_EVERY_OTHER_HALF_DAY
        )
        plans = {"エイダ": [*_stack(36), _light(42)], "リオ": [], "ノア": [do(30, _POISONED, "食べる")]}
        return play_island(island, plans)

    def test_rain_puts_the_signal_out_after_the_ship_has_noticed_it(self, run: IslandRun) -> None:
        """船が来た 6:00 に大雨が降り出すと、船は煙に気付き、狼煙は弱って見えたあと 7:30 に消える。"""
        assert run.told("エイダ", "激しい雨が降りはじめた") == run.told("エイダ", _NOTICED) == ["Day 2 6:00"]
        assert any("雨を浴びて、火が弱っている" in prompt for _, prompt in run.prompts["エイダ"])
        assert run.told("エイダ", _RAINED_OUT) == ["Day 2 7:30"]
        assert "火は付いていない。流木が 3 本、枯れ葉が 2 束積まれている" in run.scene("エイダ", 51)

    def test_person_lying_unconscious_on_the_summit_is_rescued_too(self, run: IslandRun) -> None:
        """毒のキノコで山頂に倒れ、起こされていない人も、立っている人と同じ 8:00 に助かる。"""
        assert '"背筋の伸びた、体格のいい二十代の人" (倒れて動かない)' in run.scene("エイダ", 51)
        for name in ("エイダ", "リオ", "ノア"):
            assert run.told(name, _RESCUED) == ["Day 2 8:00"]

    def test_run_ends_there_and_no_one_hears_of_another_ship(self, run: IslandRun) -> None:
        """全員が助かった tick 52 で run が終わり、戻ってくるという呼びかけも、翌日の船の知らせも誰にも届かない。"""
        assert run.last_tick == 52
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
        island = _island_whose_ships_come_on_day_two_and_three(
            tmp_path_factory.mktemp("clears"), people, RAINS_EVERY_OTHER_HALF_DAY
        )

        run = play_island(island, {"エイダ": [*_stack(36), _light(44), _light(50)], "ノア": []})

        assert run.told("エイダ", "雨で枯れ葉が湿り、何度打っても火は移らなかった。") == ["Day 2 深夜 4:00"]
        assert run.told("エイダ", "雨がやみ、空が晴れた") == ["Day 2 6:00"]
        assert run.told("エイダ", _NOTICED) == ["Day 2 7:00"]
        assert run.told("エイダ", _RESCUED) == ["Day 2 9:00"]


class TestNoOneWaitsOnTheSummit:
    """迎えが来たときに山頂が無人だった run で、誰も助からず、2 回目の船にも改めて煙が要ることと、付け直した狼煙が前の火を引き継がないことを保証する。船は 2 日早く来る。"""

    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory: pytest.TempPathFactory) -> IslandRun:
        people = {"ada": Standing("summit", _KIT), "noah": Standing("summit"), "kai": Standing("cliff_lookout")}
        island = _island_whose_ships_come_on_day_two_and_three(
            tmp_path_factory.mktemp("no_one"), people, CLEARS_EVERY_OTHER_HALF_DAY
        )
        plans = {
            "エイダ": [*_stack(20), _light(26), *walk(44, "崖の見張り台"), *walk(74, "山頂"), _light(88)],
            "ノア": [*walk(44, "崖の見張り台"), *walk(74, "山頂")],
            "カイ": [],
        }
        return play_island(island, plans, wake_after=2)

    def test_helicopter_leaves_without_anyone_and_makes_no_promise(self, run: IslandRun) -> None:
        """煙を見た船のヘリコプターは無人の山頂から去り、見張り台にいる人にそれが届く。人を乗せた知らせも、戻るという呼びかけも無く、船は見えなくなる。"""
        assert run.told("ノア", _FOUND_NO_ONE) == ["Day 2 8:00"]
        assert run.told("ノア", _TOOK) == run.told("ノア", _PROMISE) == run.told("ノア", _CAME_BACK) == []
        assert _COMING in run.scene("ノア", 50)
        assert not any(_COMING in prompt for tick, prompt in run.prompts["ノア"] if 52 <= tick < 96)

    def test_relit_signal_burns_anew_and_lasts_four_ticks_of_rain(self, run: IslandRun) -> None:
        """2 tick 雨に打たれて燃え尽きた台に、雨のやんだあと付け直した火は、弱っておらず、次の雨に 4 tick 打たれてから消える。"""
        assert "火は付いていない。流木が 3 本、枯れ葉が 2 束積まれている" in run.scene("エイダ", 82)
        assert "(火が燃え、煙が空へ上がっている)" in run.scene("エイダ", 92)
        assert run.told("エイダ", _RAINED_OUT) == ["Day 3 7:30"]
        assert run.told("エイダ", _BURNED_OUT) == []

    def test_second_ship_needs_smoke_and_rescues_those_who_relit_it(self, run: IslandRun) -> None:
        """2 回目の船は戻ってきた船ではなく新しく現れた船として見え、付け直した煙に気付き、4 tick 後に山頂の 2 人が助かる。見張り台を動かなかった人は取り残される。"""
        for name in ("エイダ", "ノア"):
            assert run.told(name, _SEEN) == ["Day 2 6:00", "Day 3 6:00"]
            assert run.told(name, _RESCUED) == ["Day 3 8:00"]
        assert run.told("カイ", _TOOK) == ["Day 3 8:00"]
        assert run.told("カイ", _STRANDED) == ["Day 3 18:00"]

    def test_second_ship_is_seen_waiting_near_the_island_until_it_takes_people(self, run: IslandRun) -> None:
        """煙に気付いた 2 回目の船は、横切る船ではなく島の近くにいる船として見え、人を乗せて去ったあとは見えない。"""
        assert _COMING in run.scene("カイ", 97)
        after = [prompt for tick, prompt in run.prompts["カイ"] if tick >= 100]
        assert after
        assert not any(_COMING in prompt for prompt in after)
        assert not any(_PASSING in prompt for tick, prompt in run.prompts["カイ"] if tick >= 96)


class TestNoOneComesToTheReturningShip:
    """翌日に戻った船を、誰も山頂で待っていなかったときのことを、本物の run の配線で保証する。船は 2 日早く来る。"""

    def test_returning_ship_leaves_without_anyone(self, tmp_path_factory: pytest.TempPathFactory) -> None:
        """1 回目の船で 2 人が助かり、残った 1 人が浜を動かないと、戻った船は 12:00 に人影を見つけられずに去り、船は見えなくなり、残った人は 18:00 に取り残される。"""
        people = {"ada": Standing("summit", _KIT), "rio": Standing("summit"), "noah": Standing("shipwreck_beach")}
        island = _island_whose_ships_come_on_day_two_and_three(
            tmp_path_factory.mktemp("stays"), people, CLEAR_ALL_ALONG
        )
        plans = {"エイダ": [*_stack(24), _light(30)], "リオ": [], "ノア": []}

        run = play_island(island, plans, wake_after=3)

        assert run.told("リオ", _RESCUED) == ["Day 2 8:00"]
        assert run.told("ノア", _PROMISE) == ["Day 2 8:00"]
        assert run.told("ノア", _FOUND_NO_ONE) == ["Day 3 12:00"]
        assert _COMING in run.scene("ノア", 97)
        after = [prompt for tick, prompt in run.prompts["ノア"] if tick >= 108]
        assert after
        assert not any(_COMING in prompt for prompt in after)
        assert run.told("ノア", _STRANDED) == ["Day 3 18:00"]


class TestOnlyTheDeadAreOnTheSummit:
    """迎えが来たとき、山頂に亡くなった人しかいなければ、誰も乗せずに去ることを、本物の run の配線で保証する。"""

    def test_helicopter_takes_no_one_and_makes_no_promise(self, tmp_path_factory: pytest.TempPathFactory) -> None:
        """狼煙を上げたあと 1 人が山頂で亡くなり、もう 1 人が見張り台へ下りると、船は煙に気付いても人影を見つけられずに去り、迎えを約束しない。"""
        people = {
            "ada": Standing("summit", _KIT),
            "noah": Standing("summit", ("reddish_stemmed_mushroom",), max_hp=10),
        }
        island = _island_whose_ships_come_on_day_two_and_three(tmp_path_factory.mktemp("dead"), people, CLEAR_ALL_ALONG)
        feed = [do(tick, _PLATFORM, "燃えている火に流木をくべる") for tick in (18, 20)]
        plans = {
            "エイダ": [*_stack(0), _light(12), *feed, *walk(48, "崖の見張り台")],
            "ノア": [do(14, _POISONED, "食べる")],
        }

        run = play_island(island, plans, rounds=56)

        assert '"背筋の伸びた、体格のいい二十代の人" (死亡している)' in run.scene("エイダ", 48)
        assert run.told("エイダ", _NOTICED) == ["Day 2 6:00"]
        assert run.told("エイダ", _FOUND_NO_ONE) == ["Day 2 8:00"]
        assert run.told("エイダ", _TOOK) == run.told("エイダ", _PROMISE) == []


class TestWhoShieldsTheFire:
    """狼煙を上げるとき風を塞ぐ人に、倒れた人も死んだ人も数えないことと、死んだ人がいても run が終わることを、本物の run の配線で保証する。"""

    def test_neither_a_fallen_nor_a_dead_companion_counts(self, tmp_path_factory: pytest.TempPathFactory) -> None:
        """そばの人が倒れているときも、死んだあとも、狼煙は「もう一人要る」と断られ、残った 1 人は取り残されて終わる。"""
        people = {
            "ada": Standing("summit", _KIT),
            "noah": Standing("summit", ("reddish_stemmed_mushroom",), max_hp=10),
        }
        island = _island_whose_ships_come_on_day_two_and_three(
            tmp_path_factory.mktemp("fallen"), people, CLEAR_ALL_ALONG
        )
        plans = {"エイダ": [*_stack(0), _light(10), _light(40)], "ノア": [do(0, _POISONED, "食べる")]}

        run = play_island(island, plans, wake_after=4)

        assert "倒れて動かない" in run.scene("エイダ", 10)
        assert "死亡している" in run.scene("エイダ", 40)
        assert len(run.told("エイダ", _ALONE)) == 2
        assert run.told("エイダ", _STRANDED) == ["Day 3 18:00"]
        assert run.told("ノア", _STRANDED) == []
        assert run.last_tick == 120


class TestFromTheShipwreckToTheLastRescue:
    """何も書き換えていない無人島で、浜に流れ着いた 4 人が材料を集めて狼煙を上げ、2 日に分かれて全員が助かるまでを、本物の run の配線で通す。"""

    @pytest.mark.timeout(35)
    def test_four_people_gather_light_the_signal_and_leave_the_island(self) -> None:
        """3 人が流木と枯れ葉を山頂へ運んで狼煙を上げ、椰子の実で飢えをしのいで、1 回目の船で助かる。森に残った 1 人は呼びかけを聞いて山頂へ行き、翌日の 12:00 に助かって、tick 204 で run が終わる。"""
        coconut = [do(0, "椰子の木", "落ちた椰子の実を拾う")]
        eat = Step(60, "use_item", {"item": "椰子の実"})
        leaves = [do(0, "積もった枯れ葉", "枯れ葉を集める")]
        wood = [do(0, "流木の山", "流木を拾う")]
        to_the_palms = walk(0, "拠点", "森の入口")
        to_the_summit = walk(0, "深い森", "川の上流", "高地の泉", "山麓", "山道", "山頂")
        carrying_leaves = [*wood, *to_the_palms, *coconut, *walk(0, "森の広場"), *leaves, *to_the_summit]
        carrying_wood = [*wood, *to_the_palms, *coconut, *walk(0, "森の広場"), *to_the_summit]
        plans = {
            "リオ": [*carrying_leaves, *_stack(0), eat, _light(130)],
            "ノア": [*carrying_leaves, *_stack(0), eat],
            "カイ": [*carrying_wood, do(0, _PLATFORM, "流木を積む"), eat],
            "エイダ": [
                *to_the_palms,
                *coconut,
                eat,
                Step(120, "use_item", {"item": "椰子の実"}),
                *walk(149, "拠点", *_SUMMIT_FROM_THE_BEACH[1:]),
            ],
        }

        run = play_island(SURVIVAL_ISLAND, plans, seed=41, wake_after=40)

        for name in ("リオ", "ノア", "カイ"):
            assert run.told(name, _RESCUED) == ["Day 4 8:00"]
            assert "HP: 良好" in run.scene(name, 144)
        assert run.told("エイダ", _PROMISE) == ["Day 4 8:00"]
        assert run.told("エイダ", _RESCUED) == ["Day 5 12:00"]
        assert run.last_tick == 204
        assert all(run.told(name, "襲われた") == [] for name in plans)
