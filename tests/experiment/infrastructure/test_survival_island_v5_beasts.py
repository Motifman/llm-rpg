from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from tests.support.survival_island_play import (
    CLEAR_ALL_ALONG,
    IslandRun,
    Standing,
    Step,
    do,
    play_island,
    walk,
    write_arranged_island,
)

_TORCH_KIT = ("driftwood", "dry_leaves", "flint")
_STRIKE, _BITTEN, _DIED = "打ちかかる", "襲われた", "地に崩れ落ち、動かなくなった"
_WOLF, _SNAKE, _DOG, _CRAB = "野犬", "大蛇", "片耳の野犬", "大きなカニ"
_HOWL, _SLITHER = "獣の長い遠吠えが、森に響きわたった。", "沼の泥を、重いものが這う音がした。"
_CRAB_IN_VIEW = "隣の干潟の岩の間を、ひと抱えもあるカニが歩いている。"
_BLEEDS, _POISONED = "出血: 傷口から血が流れ続けている。", "毒: 噛まれた所が熱く腫れ、吐き気がする。"
_BLOOD_STOPS, _FEVER_GOES = "傷口の血が止まった。", "体の熱と吐き気が引いた。"
_NOAH, _RIO = "背筋の伸びた、体格のいい二十代の人", "日に焼けた手をした、寡黙そうな三十代の人"
_TREAT, _WAKE = "包帯と薬で、立っている相手の手当てをする", "薬と包帯で手当てして起こす"
_BEAM = "崩れた梁"
_PROP, _CRAWL_LOOSE, _CRAWL_PROPPED = (
    "流木をつっかいにして梁を支える",
    "軋む梁の下を這って、棚の奥に手を伸ばす",
    "支えた梁の下を這って、棚の奥に手を伸ばす",
)


def _torch_in_hand(tick: int) -> list[Step]:
    return [
        do(tick, "流木", "枯れ葉の束を巻いて火を付け、たいまつにする"),
        Step(tick, "hold_item", {"item": "たいまつ"}),
    ]


def _island_where_every_bite_festers(folder: Path, people: Mapping[str, Standing]) -> Path:
    """噛まれれば必ず出血か毒が付き、手当てしなければ 60 tick 続く写し。倒れた人が亡くなる (30 tick) より長く残る。"""
    island = write_arranged_island(folder, people, CLEAR_ALL_ALONG)
    written, changed = re.subn(
        r"(add_status_effect: \{ status_effect: \w+), ticks: \d+, chance: [\d.]+",
        r"\g<1>, ticks: 60, chance: 1",
        island.read_text(encoding="utf-8"),
    )
    assert changed == 4, changed
    island.write_text(written, encoding="utf-8")
    return island


class TestBeastsOfTheNight:
    """野犬と大蛇が、夜と未明にだけ決まった場所に現れ、倒した獣は戻らないことを、本物の run の配線で保証する。"""

    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory: pytest.TempPathFactory) -> IslandRun:
        """ノアはたいまつを持って夜の沼で大蛇を倒し、翌晩もそこに立つ。カイは 2 晩とも明かり無しで深い森に入る。エイダは深い森、リオは沼で昼を過ごし、夜の前に出る。エイダは未明に、たいまつを持って深い森へ戻る。"""
        people = {
            "noah": Standing("campsite", _TORCH_KIT),
            "kai": Standing("forest_clearing"),
            "ada": Standing("deep_forest", _TORCH_KIT),
            "rio": Standing("swamp"),
        }
        plans = {
            "ノア": [*_torch_in_hand(18), *walk(26, "沼地"), do(0, _SNAKE, _STRIKE), do(0, _SNAKE, _STRIKE)],
            "カイ": [*walk(26, "深い森", "川の上流"), *walk(74, "深い森", "川の上流")],
            "エイダ": [
                *walk(22, "川の上流"),
                *_torch_in_hand(32),
                *walk(40, "深い森"),
                do(0, _WOLF, _STRIKE),
                do(0, _WOLF, _STRIKE),
                *walk(60, "川の上流"),
            ],
            "リオ": walk(22, "拠点"),
        }
        island = write_arranged_island(tmp_path_factory.mktemp("night"), people, CLEAR_ALL_ALONG)
        return play_island(island, plans, rounds=82, wake_after=5)

    def test_nobody_is_hurt_there_by_day(self, run: IslandRun) -> None:
        """Day 1 の 6:00 から 17:00 まで深い森と沼にいて、夜の前に出た 2 人は、Day 1 のあいだ一度も襲われない。"""
        assert {bite.split()[1] for bite in run.told("エイダ", _BITTEN)} == {"2"}
        assert run.told("リオ", _BITTEN) == []

    def test_wolf_bites_in_the_dark_and_does_not_follow_to_the_river(self, run: IslandRun) -> None:
        """明かりの無い人は、深い森に着くたびに何かに 1 回襲われ、打ちかかることはできない。川の上流へ出れば、もう襲われない。倒されていない野犬は、翌晩も現れる。"""
        bites = run.told("カイ", "暗闇から何かに襲われた。")

        assert [bite.split()[1] for bite in bites] == ["1", "2"]
        assert run.told("カイ", _BITTEN) == bites
        in_the_dark = run.scene("カイ", 30)
        assert "現在地: 深い森" in in_the_dark
        assert "暗がりに何かがいる" in in_the_dark
        assert _STRIKE not in in_the_dark

    def test_wolf_is_still_there_before_dawn_and_flees_after_two_strikes(self, run: IslandRun) -> None:
        """日付が変わったあとの未明 3:00 に深い森へ着いた人も、野犬に襲われる。2 回打ちかかると、野犬は倒れずに小川へ逃げ、朝まで戻らない。"""
        assert run.told("エイダ", _BITTEN) == ["Day 2 深夜 3:00"]
        assert run.told("エイダ", f"{_WOLF}が身を翻した。") == ["Day 2 深夜 3:30"]
        assert run.told("エイダ", f"{_WOLF}が「森の小川」の方へ去っていった。") == ["Day 2 深夜 4:00"]
        assert "現在地: 深い森" in run.scene("エイダ", 46)

    def test_killed_snake_does_not_come_back_the_next_night(self, run: IslandRun) -> None:
        """たいまつを持つ人は大蛇に 2 回打ちかかって倒し、翌晩も沼に立っていて、襲われるのは最初の 1 回だけになる。"""
        assert run.told("ノア", f"{_SNAKE}が{_DIED}") == ["Day 1 21:30"]
        assert run.told("ノア", _BITTEN) == ["Day 1 21:00"]
        assert "現在地: 沼地" in run.scene("ノア", 76)
        assert "時刻帯: 夜" in run.scene("ノア", 76)

    def test_sounds_an_hour_before_dark_tell_which_beasts_are_left(self, run: IslandRun) -> None:
        """夜の 1 時間前の 17:00 に、深い森と沼から音が届く。鳴った場所にいる人にも、拠点にいる人にも、同じ文で届く。大蛇を倒した翌日は沼の音だけが止み、野犬の遠吠えは続く。"""
        assert run.told("ノア", _SLITHER) == run.told("リオ", _SLITHER)[:1] == ["Day 1 17:00"]
        assert run.told("エイダ", _HOWL)[:1] == ["Day 1 17:00"]
        assert run.told("ノア", _HOWL) == ["Day 1 17:00", "Day 2 17:00"]


class TestCrabOnTheFlats:
    """干潟のカニが、満潮のあいだだけいなくなり、倒せば潮が引いても戻らないことを、本物の run の配線で保証する。"""

    def test_crab_is_gone_only_while_the_tide_is_high(self, tmp_path: Path) -> None:
        """浜からカニが見え、干潟に入ると挟まれる。満潮のあいだは浜からも見えず、貝を採っても襲われない。潮が引いたあとの tick に、またカニが現れて襲う。"""
        island = write_arranged_island(tmp_path, {"noah": Standing("shipwreck_beach")}, CLEAR_ALL_ALONG)
        gather = do(0, "貝の岩棚", "貝を採る")
        plans = {"ノア": [*walk(3, "干潟", "難破船の浜"), *walk(100, "干潟"), gather, gather]}

        run = play_island(island, plans, rounds=134, wake_after=3)

        assert _CRAB_IN_VIEW in run.scene("ノア", 0)
        assert "現在地: 難破船の浜" in run.scene("ノア", 98)
        assert _CRAB_IN_VIEW not in run.scene("ノア", 98)
        assert len(run.told("ノア", "岩から貝を三つ剥がし取った。")) == 2
        assert [bite.split()[1] for bite in run.told("ノア", f"{_CRAB}に{_BITTEN}")] == ["1", "4"]
        assert run.told("ノア", f"{_CRAB}に{_BITTEN}")[1] == "Day 4 深夜 0:30"

    def test_killed_crab_does_not_come_back_with_the_low_tide(self, tmp_path: Path) -> None:
        """4 回打ちかかって倒すと、入江からカニは見えなくなり、次の潮が引いたあとも干潟に現れない。"""
        island = write_arranged_island(
            tmp_path, {"noah": Standing("tidal_pools"), "ada": Standing("hidden_cove")}, CLEAR_ALL_ALONG
        )
        plans = {"ノア": [do(0, _CRAB, _STRIKE)] * 4, "エイダ": []}

        run = play_island(island, plans, rounds=140, wake_after=3)

        assert _CRAB_IN_VIEW in run.scene("エイダ", 0)
        assert run.told("ノア", f"{_CRAB}が{_DIED}")
        assert _CRAB_IN_VIEW not in run.scene("エイダ", 20)
        assert {bite.split()[1] for bite in run.told("ノア", _BITTEN)} == {"1"}
        assert "現在地: 干潟" in run.scene("ノア", 136)


class TestDogAtTheWreck:
    """墜落機の野犬が、昼でも着いた人を襲い、縄張りの外へは追わず、倒せば荷を探せることを、本物の run の配線で保証する。"""

    def test_dog_stays_at_the_wreck_until_two_people_kill_it(self, tmp_path: Path) -> None:
        """昼に 1 人で着くと襲われ、沼へ戻れば追われない。2 人で行けば倒せて、そのあとコックピットから救急用品を取れる。"""
        island = write_arranged_island(tmp_path, {"noah": Standing("swamp"), "rio": Standing("swamp")}, CLEAR_ALL_ALONG)
        strikes = [do(0, _DOG, _STRIKE)] * 2
        plans = {
            "ノア": [
                *walk(0, "墜落機の残骸", "沼地"),
                *walk(10, "墜落機の残骸"),
                *strikes,
                do(14, "コックピット", "コックピットを漁る"),
            ],
            "リオ": [*walk(10, "墜落機の残骸"), *strikes],
        }

        run = play_island(island, plans, rounds=20)

        assert "犬の足跡が、墜落機のほうへ何度も行き来している。" in run.scene("ノア", 0)
        assert run.told("ノア", f"{_DOG}に{_BITTEN}")[0] == "Day 1 7:00"
        assert len(run.told("ノア", _BITTEN)) + len(run.told("リオ", _BITTEN)) == 2
        assert run.told("ノア", f"{_DOG}が{_DIED}")
        assert '"救急用品"' in run.scene("ノア", 18)


class TestTreatingBites:
    """獣に噛まれて付いた出血と毒が、救急用品の 3 通りの使い方のどれでも、両方とも治ることを、噛まれれば必ず長く付くようにした写しと、本物の run の配線で保証する。"""

    _TO_BOTH_BEASTS = walk(20, "墜落機の残骸", "沼地", "拠点")
    """Day 1 の 17:00 に野犬、18:00 に大蛇に噛まれ、18:30 に拠点へ戻る。"""

    _TO_THE_DOG_BY_DAY = walk(4, "沼地", "墜落機の残骸", "沼地", "拠点")
    """夜になる前に墜落機の野犬にだけ噛まれ、拠点へ戻る。"""

    def test_person_treats_their_own_bites(self, tmp_path: Path) -> None:
        """噛まれた本人が救急用品を使うと、出血と毒が終わった文がその場で届き、症状の行が消え、HP が 30 戻る。"""
        run = play_island(
            _island_where_every_bite_festers(tmp_path, {"noah": Standing("swamp", ("first_aid",))}),
            {"ノア": [*self._TO_BOTH_BEASTS, do(28, "救急用品", "自分の手当てをする")]},
            rounds=34,
        )

        assert _BLEEDS in run.scene("ノア", 27)
        assert _POISONED in run.scene("ノア", 27)
        assert run.told("ノア", _BLOOD_STOPS) == run.told("ノア", _FEVER_GOES) == ["Day 1 20:30"]
        assert _BLEEDS not in run.scene("ノア", 31)
        assert _POISONED not in run.scene("ノア", 31)
        assert run.body("ノア", "HP", 31) == run.body("ノア", "HP", 28) + 30

    def test_standing_companion_is_treated_only_when_bleeding_or_poisoned(self, tmp_path: Path) -> None:
        """救急用品を持つ人に、噛まれて立っている仲間への手当てだけが出て、噛まれる前の仲間には何も出ない。出血だけの仲間にも出る。手当てすると出血と毒が両方終わり、見え方も操作も消え、HP が 30 戻る。"""
        people = {
            "noah": Standing("swamp"),
            "rio": Standing("campsite"),
            "ada": Standing("campsite", ("first_aid", "first_aid")),
        }
        plans = {
            "ノア": self._TO_BOTH_BEASTS,
            "リオ": self._TO_THE_DOG_BY_DAY,
            "エイダ": [do(28, _NOAH, _TREAT)],
        }

        run = play_island(_island_where_every_bite_festers(tmp_path, people), plans, rounds=34)

        assert f'"{_RIO}"' in run.scene("エイダ", 0)
        assert _RIO not in run.offered("エイダ", 0)
        bitten = run.scene("エイダ", 28)
        assert f'"{_NOAH}" (傷口から血を流している) (青ざめて、脂汗をかいている)' in bitten
        assert f'"{_RIO}" (傷口から血を流している)\n' in bitten
        assert run.offered("エイダ", 28)[_NOAH] == f'"{_TREAT}"'
        assert run.offered("エイダ", 28)[_RIO] == f'"{_TREAT}"'
        assert run.told("ノア", _BLOOD_STOPS) == run.told("ノア", _FEVER_GOES) == ["Day 1 20:30"]
        assert run.told("ノア", "薬を塗り、包帯を巻いてくれた。") == ["Day 1 20:30"]
        assert run.body("ノア", "HP", 31) == run.body("ノア", "HP", 28) + 30
        assert _RIO in run.offered("エイダ", 31)
        assert _NOAH not in run.offered("エイダ", 31)
        assert "脂汗" not in run.scene("エイダ", 31)

    def test_fallen_companion_wakes_up_without_bleeding_or_poison(self, tmp_path: Path) -> None:
        """噛まれて倒れた仲間には起こす手当てだけが出る。起きた人の体には出血も毒も無く、HP は上限の 4 割と 30 に戻ったまま減らない。出血したまま亡くなった仲間には、救急用品を持っていても手当ての操作は出ない。"""
        people = {
            "noah": Standing("swamp", max_hp=40),
            "rio": Standing("campsite", max_hp=15),
            "ada": Standing("campsite", ("first_aid", "first_aid")),
        }
        plans = {
            "ノア": self._TO_BOTH_BEASTS,
            "リオ": self._TO_THE_DOG_BY_DAY,
            "エイダ": [do(28, _NOAH, _WAKE)],
        }

        run = play_island(_island_where_every_bite_festers(tmp_path, people), plans, rounds=50)

        assert f'"{_NOAH}" (倒れて動かない)' in run.scene("エイダ", 28)
        assert run.offered("エイダ", 28)[_NOAH] == f'"{_WAKE}"'
        assert run.told("ノア", "目が覚めた。") == ["Day 1 20:00"]
        assert run.body("ノア", "HP", 31) == 40
        assert _BLEEDS not in run.scene("ノア", 31)
        assert _POISONED not in run.scene("ノア", 31)
        assert f'"{_RIO}" (死亡している)' in run.scene("エイダ", 46)
        assert '"救急用品"' in run.scene("エイダ", 46)
        assert _RIO not in run.offered("エイダ", 46)

    @pytest.mark.parametrize("treatment", [_WAKE, _TREAT], ids=["waking_the_fallen", "treating_the_standing"])
    def test_every_treatment_of_the_dead_is_refused_for_the_same_reason(self, tmp_path: Path, treatment: str) -> None:
        """亡くなった仲間に、救急用品のどちらの手当てを選んでも「相手はもう息をしていなかった。」と断られ、「倒れていなかった」とは言われない。救急用品は減らず、相手は死亡しているまま (#2689)。"""
        people = {"rio": Standing("campsite"), "ada": Standing("campsite", ("first_aid",))}
        island = write_arranged_island(tmp_path, people, CLEAR_ALL_ALONG)
        written = island.read_text(encoding="utf-8")
        assert written.count("\nhappenings:\n") == 1
        rio_dies = (
            "\nhappenings:\n  rio_dies:\n    condition: { tick_at_least: 1 }\n    once: true\n"
            "    effect: { kill: { who: { named: rio } } }\n"
        )
        island.write_text(written.replace("\nhappenings:\n", rio_dies), encoding="utf-8")

        run = play_island(island, {"リオ": [], "エイダ": [do(2, _RIO, treatment)]}, rounds=5)

        scene = run.scene("エイダ", 4)
        assert f"「{treatment}」は、いまできなかった。相手はもう息をしていなかった。" in run.lived["エイダ"]
        assert "倒れていなかった" not in run.lived["エイダ"]
        assert f'"{_RIO}" (死亡している)' in scene
        assert '"救急用品"' in scene


class TestCrumblingBeam:
    """観測拠点跡の梁が、そのまま潜る人を傷つけ、流木で支えれば傷つけず、海図の切れ端を 1 回だけ渡すことを、本物の run の配線で保証する。"""

    def _play(
        self, folder: Path, noah: tuple[str, ...], ada: tuple[str, ...], plans: Mapping[str, Sequence[Step]]
    ) -> IslandRun:
        people = {
            "noah": Standing("observation_outpost_ruins", noah),
            "ada": Standing("observation_outpost_ruins", ada),
        }
        return play_island(write_arranged_island(folder, people, CLEAR_ALL_ALONG), plans, rounds=18)

    def test_crawling_under_the_loose_beam_hurts_and_draws_blood(self, tmp_path: Path) -> None:
        """流木の無い人には潜る操作だけが出る。潜ると海図の切れ端が手に入り、15 の痛手のあと 12 tick 血が流れ、合わせて 27 減る。棚が空になると、潜る操作も、流木を持つ人が梁を支える操作も出ない。"""
        run = self._play(
            tmp_path,
            (),
            ("driftwood",),
            {"ノア": [do(0, _BEAM, _CRAWL_LOOSE)], "エイダ": [do(4, _BEAM, _CRAWL_LOOSE)]},
        )

        assert run.offered("ノア", 0)[_BEAM] == f'"{_CRAWL_LOOSE}"'
        assert '"海図の切れ端"' in run.scene("ノア", 3)
        assert _BLEEDS in run.scene("ノア", 3)
        assert run.body("ノア", "HP", 16) == 73
        assert run.offered("エイダ", 0)[_BEAM] == f'"{_PROP}", "{_CRAWL_LOOSE}"'
        assert '"流木"' in run.scene("エイダ", 4)
        assert _BEAM not in run.offered("エイダ", 4)
        assert '"海図の切れ端"' not in run.scene("エイダ", 8)

    def test_propped_beam_hurts_nobody(self, tmp_path: Path) -> None:
        """流木を持つ人が梁を支えると流木が無くなり、ほかの人が潜っても傷つかずに海図の切れ端が手に入る。そのあとは、誰にも梁の操作が出ない。"""
        run = self._play(
            tmp_path,
            ("driftwood", "driftwood"),
            (),
            {
                "ノア": [do(0, _BEAM, _PROP), do(8, _BEAM, _CRAWL_PROPPED)],
                "エイダ": [do(4, _BEAM, _CRAWL_PROPPED)],
            },
        )

        assert run.offered("ノア", 0)[_BEAM] == f'"{_PROP}", "{_CRAWL_LOOSE}"'
        assert run.offered("エイダ", 4)[_BEAM] == f'"{_CRAWL_PROPPED}"'
        assert '"流木" x2' in run.scene("ノア", 0)
        assert '"流木" x2' not in run.scene("ノア", 4)
        assert '"海図の切れ端"' in run.scene("エイダ", 8)
        assert run.body("エイダ", "HP", 16) == 100
        assert _BEAM not in run.offered("ノア", 8)
        assert '"海図の切れ端"' not in run.scene("ノア", 12)
