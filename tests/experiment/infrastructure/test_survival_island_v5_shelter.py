from __future__ import annotations

import pytest

from tests.support.survival_island_play import (
    CLEAR_AFTER_THE_STORM,
    CLEAR_ALL_ALONG,
    IslandRun,
    Standing,
    Step,
    do,
    play_island,
    walk,
    write_arranged_island,
)

_STORM_ON_THE_FIRST_EVENING = ("rain", "{ clear: 1 }")
_FRAME, _BED = "避難所", "葉を敷いた寝床"
_ENTER = {"move": "避難所に入る"}
_BACK_AND_FORTH = walk(0, *["森の入口", "拠点"] * 7)
_TAKE = "倒れた相手の持ち物を取る"
_KAI = "派手な上着を着た、十代の人"


class TestStormyNightInTheShelter:
    """屋根を葺いた避難所が、眠る人の疲れを早く取り、嵐の痛手から守ることを、本物の run の配線で保証する。"""

    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory: pytest.TempPathFactory) -> IslandRun:
        """Day 1 の 18:00 から Day 2 の 6:00 まで嵐になる島。エイダは避難所で眠り、ノアとカイは外、リオは洞窟の入口にいる。"""
        people = {
            "ada": Standing("campsite", ("driftwood", "driftwood", "vine_rope")),
            "noah": Standing("campsite", ("first_aid",)),
            "rio": Standing("cave_entry"),
            "kai": Standing("campsite", ("flint", "driftwood"), max_hp=5),
        }
        island = write_arranged_island(tmp_path_factory.mktemp("shelter"), people, _STORM_ON_THE_FIRST_EVENING)
        plans = {
            "エイダ": [
                do(0, _BED, "横になって眠る"),
                *_BACK_AND_FORTH,
                do(0, _FRAME, "屋根を葺く"),
                Step(0, "set_sub_location", _ENTER),
                do(20, _BED, "横になって眠る"),
                do(21, _BED, "横になって眠る"),
                do(22, _BED, "横になって眠る"),
                do(48, _KAI, _TAKE, item="火打ち石"),
            ],
            "ノア": [
                Step(0, "set_sub_location", _ENTER),
                *_BACK_AND_FORTH,
                do(50, "救急用品", "自分の手当てをする"),
            ],
            "リオ": [],
            "カイ": [],
        }
        return play_island(island, plans, rounds=56)

    def test_frame_without_a_roof_gives_neither_a_bed_nor_shelter(self, run: IslandRun) -> None:
        """屋根を葺く前は、中へ入ろうとしても、寝床で眠ろうとしても断られ、疲れは取れない。"""
        assert len(run.told("ノア", "避難所には屋根が無く、入っても雨風はしのげそうになかった。")) == 1
        assert len(run.told("エイダ", "葉の上に横になり、目を閉じた。")) == 3
        assert "(屋根が無い。流木を二本渡して蔓のロープで縛れば、葺けそうだ)" in run.scene("エイダ", 0)
        assert "(屋根が葺かれ、雨風をしのげる)" in run.scene("エイダ", 20)

    def test_sleep_takes_away_three_times_the_fatigue_of_waiting(self, run: IslandRun) -> None:
        """8 tick 眠ると疲れが 24 取れ、同じ 8 tick を外で待った人は 8 しか取れない。"""
        asleep_from, awake_at = next(
            (before, after)
            for (before, _), (after, _) in zip(run.prompts["エイダ"], run.prompts["エイダ"][1:], strict=False)
            if after - before == 8
        )

        assert run.body("エイダ", "疲労", asleep_from) - run.body("エイダ", "疲労", awake_at) == 24
        assert run.body("ノア", "疲労", 24) - run.body("ノア", "疲労", 32) == 8

    def test_storm_hurts_only_those_left_in_the_open(self, run: IslandRun) -> None:
        """嵐が過ぎたとき、外にいた人は HP を 12 失い、避難所で眠っていた人と、洞窟の入口にいた人は減っていない。"""
        assert run.body("ノア", "HP", 48) == 88
        assert run.body("エイダ", "HP", 48) == 100
        assert run.body("リオ", "HP", 48) == 100

    def test_person_felled_by_the_storm_stays_down_until_it_passes(self, run: IslandRun) -> None:
        """嵐の痛手で倒れた人は、嵐が続いても倒れたままでいて、run は止まらない。"""
        assert f'"{_KAI}" (倒れて動かない)' in run.scene("ノア", 46)
        assert run.last_tick == 56

    def test_flint_can_be_taken_only_from_someone_who_has_fallen(self, run: IslandRun) -> None:
        """立っている相手には出ない「持ち物を取る」が、倒れると出て、選んだ品だけが手に入り、見ていた人に伝わる。"""
        assert _TAKE not in run.scene("エイダ", 0)
        assert _TAKE in run.scene("エイダ", 48)
        assert '"火打ち石"' in run.scene("エイダ", 50)
        assert f'"{_KAI}" (倒れて動かない) 持ち物: 流木' in run.scene("ノア", 52)
        assert run.told("ノア", f"倒れた{_KAI}の持ち物を探っている。")

    def test_first_aid_on_oneself_says_what_happened(self, run: IslandRun) -> None:
        """救急用品で自分の手当てをすると、HP が 88 から上限の 100 まで戻り、使い切ったことが文で届き、品物は無くなる。"""
        assert run.told("ノア", "薬を塗り、包帯を巻いた。痛みが引いていく。包帯と薬は使い切った。")
        assert run.body("ノア", "HP", 53) == 100
        assert '"救急用品"' not in run.scene("ノア", 53)


class TestRefusedEntryIsNotRecordedAsDone:
    """区画に入るのを断られた 1 手が、本人の【直近の出来事】に、済んだこととしてではなく、しようとしたこととして残ることを、本物の run の配線で保証する (#2760)。"""

    @pytest.fixture(scope="class")
    def recent(self, tmp_path_factory: pytest.TempPathFactory) -> str:
        """拠点のエイダが、屋根の無い避難所に入ろうとして断られ、屋根を葺いてからもう一度入ったあとの【直近の出来事】。"""
        island = write_arranged_island(
            tmp_path_factory.mktemp("refused_entry"),
            {"ada": Standing("campsite", ("driftwood", "driftwood", "vine_rope"))},
            CLEAR_ALL_ALONG,
        )
        plans = {
            "エイダ": [
                Step(0, "set_sub_location", _ENTER),
                do(0, _FRAME, "屋根を葺く"),
                Step(0, "set_sub_location", _ENTER),
            ]
        }
        _, last_prompt = play_island(island, plans, rounds=5).prompts["エイダ"][-1]
        return last_prompt[last_prompt.index("【直近の出来事】") : last_prompt.index("【思い出せる出来事】")]

    def test_refused_entry_reads_as_an_attempt(self, recent: str) -> None:
        """断られた 1 手は「[行動] 避難所の中へ位置を移そうとした」の行になり、そのあとに断りの文が届く。"""
        attempted = recent.index("] [行動] 避難所の中へ位置を移そうとした\n")
        assert recent.index("避難所には屋根が無く、入っても雨風はしのげそうになかった。") > attempted

    def test_entry_reads_as_done_only_once_it_succeeds(self, recent: str) -> None:
        """「[行動] 避難所の中へ位置を移した」の行は、屋根を葺いたあとに入れた 1 回だけ出て、その前の断られた 1 手には出ない。"""
        done = "] [行動] 避難所の中へ位置を移した\n"
        assert recent.count(done) == 1
        assert recent.index(done) > recent.index("] [行動] 「避難所」で屋根を葺く\n")


class TestBelongingsOfTheDead:
    """火打ち石を持ったまま亡くなった人がいても、残った人が狼煙を上げられることを、本物の run の配線で保証する。"""

    def test_flint_taken_from_the_dead_lights_the_signal(self, tmp_path_factory: pytest.TempPathFactory) -> None:
        """亡くなった人には「持ち物を取る」が出て、火打ち石を取ると見ていた人に伝わり、その火打ち石で狼煙が付く。立っている人には出ない。"""
        noah, rio = "背筋の伸びた、体格のいい二十代の人", "日に焼けた手をした、寡黙そうな三十代の人"
        platform, mushroom = "古い石組みの台", "reddish_stemmed_mushroom"
        people = {
            "ada": Standing("summit", (*["driftwood"] * 3, *["dry_leaves"] * 2)),
            "noah": Standing("summit", ("flint", mushroom), max_hp=10),
            "rio": Standing("summit"),
        }
        island = write_arranged_island(tmp_path_factory.mktemp("dead"), people, CLEAR_ALL_ALONG)
        plans = {
            "エイダ": [
                do(34, noah, _TAKE, item="火打ち石"),
                do(34, platform, "流木を積む"),
                do(34, platform, "枯れ葉を敷く"),
                do(34, platform, "狼煙を上げる"),
            ],
            "ノア": [do(0, "軸の赤みがかったキノコ", "食べる")],
            "リオ": [],
        }

        run = play_island(island, plans, rounds=46)

        scene = run.scene("エイダ", 34)
        operations = run.offered("エイダ", 34)
        assert f'"{noah}" (死亡している) 持ち物: 火打ち石' in scene
        assert _TAKE in operations[noah]
        assert f'"{rio}"' in scene
        assert rio not in operations
        assert run.told("エイダ", "倒れた相手の持ち物から、品を取り出した。")
        assert run.told("リオ", f"倒れた{noah}の持ち物を探っている。")
        assert run.told("エイダ", "流木に火が回り、煙が空へ上がった。")


class TestBirdsInTheForest:
    """鳥の声が、晴れか曇りの日の朝と昼にだけ聞こえることを、条件が揃えば必ず鳴くようにした写しと、本物の run の配線で保証する。"""

    @pytest.mark.parametrize(
        ("weather", "days_with_birds"),
        [(CLEAR_AFTER_THE_STORM, ["1", "3"]), (_STORM_ON_THE_FIRST_EVENING, [])],
        ids=["cloudy_then_storm_by_day_then_clear", "rain_and_heavy_rain_by_day"],
    )
    def test_birds_sing_only_by_day_in_clear_or_cloudy_weather(
        self, tmp_path_factory: pytest.TempPathFactory, weather: tuple[str, str], days_with_birds: list[str]
    ) -> None:
        """離れた浜に、曇りの Day 1 と晴れた Day 3 は、run の始まる tick を除いて、6:00 から 17:30 まで毎 tick 届く。同じ日の夜と、昼が嵐、雨、大雨の日には 1 度も届かない。"""
        island = write_arranged_island(tmp_path_factory.mktemp("birds"), {"ada": Standing("shipwreck_beach")}, weather)
        written = island.read_text(encoding="utf-8")
        assert written.count("- chance: 0.08\n") == 1
        island.write_text(written.replace("- chance: 0.08\n", "- chance: 1\n"), encoding="utf-8")
        rounds = 140 if days_with_birds else 72

        heard = play_island(island, {"エイダ": []}, rounds=rounds, wake_after=12).told(
            "エイダ", "遠くで、鳥の鳴く声がした。"
        )

        every_tick_by_day = [
            f"Day {day} {hour}:{minute}" for day in days_with_birds for hour in range(6, 18) for minute in ("00", "30")
        ]
        assert heard == every_tick_by_day[1:]


class TestLookoutRock:
    """見張り台から、船の通る日が読み取れることと、見えないときは読めないことを、本物の run の配線で保証する。"""

    def test_sea_tells_the_days_of_the_ships_only_when_it_can_be_seen(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        """朝に海を見渡すと船が四日目と五日目の朝に通ると分かり、夜と嵐のあいだは、それぞれの理由で見えないと返る。"""
        island = write_arranged_island(
            tmp_path_factory.mktemp("lookout"), {"ada": Standing("cliff_lookout")}, CLEAR_AFTER_THE_STORM
        )
        look = [do(tick, "見晴らしの岩", "海を見渡す") for tick in (0, 30, 50)]

        run = play_island(island, {"エイダ": look}, rounds=54)

        assert run.told("エイダ", "船がこの島の沖を通るのは、四日目の朝と五日目の朝の二度きりだ。") == ["Day 1 6:00"]
        assert len(run.told("エイダ", "海は暗く、沖の様子は見えなかった。")) == 1
        assert len(run.told("エイダ", "叩きつける雨と波しぶきで、沖は見えなかった。")) == 1


class TestTideLetsPeopleOutInTime:
    """満潮で洞窟に閉じこめられた人が、潮が引いたあと 1 回目の船に間に合うことを、本物の run の配線で保証する。"""

    def test_person_shut_in_the_cave_reaches_the_first_ship(self, tmp_path_factory: pytest.TempPathFactory) -> None:
        """洞窟の内部にいた人は、Day 4 の 0:00 に潮が引くと山頂へ歩いて着き、狼煙を上げた 2 人と一緒に 8:00 に助かる。"""
        platform = "古い石組みの台"
        kit = ("flint", *["driftwood"] * 3, *["dry_leaves"] * 2)
        people = {"ada": Standing("summit", kit), "rio": Standing("summit"), "kai": Standing("cave_inner")}
        island = write_arranged_island(tmp_path_factory.mktemp("tide"), people, CLEAR_AFTER_THE_STORM)
        light = [
            do(100, platform, "流木を積む"),
            do(100, platform, "枯れ葉を敷く"),
            do(130, platform, "狼煙を上げる"),
        ]
        out = [Step(133, "travel_to", {"destination": to}) for to in ("洞窟の入口", "山麓", "山道", "山頂")]

        run = play_island(island, {"エイダ": light, "リオ": [], "カイ": out}, wake_after=6)

        assert run.told("カイ", "海水が引き、洞窟の通路がまた通れるようになった。") == ["Day 4 深夜 0:00"]
        assert run.told("カイ", "あなたは迎えに拾われ、島を離れた。") == ["Day 4 8:00"]
        assert run.last_tick == 148
