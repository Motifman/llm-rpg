from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ai_rpg_world.being.contract import AgentMove, JsonValue, OccurrenceOrder, OwnAction, TextWithPeople
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
    WorldTimePassed,
)
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.describe_action_taken import (
    ActionTakenForActor,
    DescribeActionTaken,
    DescribeActionTakenCommand,
)
from ai_rpg_world.game_world.application.describe_scene import DescribeScene, DescribeSceneCommand
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import TakeChosenAction, TakeChosenActionCommand
from ai_rpg_world.game_world.application.tell_current_time import TellCurrentTime, TellCurrentTimeCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore

_MINE_VILLAGE = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_WORLD = WorldId("world")
_GEN = PersonId("gen")
_SAYO = PersonId("sayo")
_OFFICE = SpotId("company_office")
_OPEN_SAFE = "番号を合わせて金庫を開ける"


@pytest.fixture(scope="module")
def mine_village() -> WorldDesign:
    return load_scenario(_MINE_VILLAGE).design


class _GenAndSayoAt:
    """廃坑の山村 v2 を開き、ゲンとサヨが自分の名前で入って、決めた場所 (既定は金庫のある鉱山会社の事務所) へ移る。行動するのは、決めなければゲン。"""

    def __init__(self, design: WorldDesign, spot: SpotId = _OFFICE) -> None:
        self._spot = spot
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="mine_village_v2",
            scenario_hash="mine_village_v2",
            design=design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        self.scope = CommandScope(store, CommittedEventsDistributor())
        self.scope.run(lambda session: self._move_to_office(session, design))
        self._take = TakeChosenAction(self.scope, design, SettleWorldConditions(self.scope, design))
        self.describe = DescribeActionTaken(_WORLD, self.scope, design, design.day_night_declaration())
        self.tell_time = TellCurrentTime(self.scope, design.day_night, design.clock_wording)
        self._pass_time = AcceptWorldTimePassage(self.scope, design)
        self._design = design

    def _move_to_office(self, session: WorldSession, design: WorldDesign) -> None:
        for person, name in ((_GEN, "ゲン"), (_SAYO, "サヨ")):
            session.people_register().name(person, DisplayName(name))
            session.aggregates().whereabouts().teleport(
                PersonBody(person), design.nouns.spot_of(self._spot), WorldTick(0)
            )

    def result_of(self, tool_name: str, *, by: PersonId = _GEN, **arguments: JsonValue) -> ActionTakenForActor:
        move = AgentMove(call_id="call_1", tool_name=tool_name, arguments=arguments)
        reply = self._take(TakeChosenActionCommand(by, move))
        return self.describe(DescribeActionTakenCommand(reply=reply, call_id="call_1"))

    def pass_ticks(self, count: int) -> None:
        for _ in range(count):
            assert isinstance(self._pass_time(AcceptWorldTimePassageCommand()), WorldTimePassed)

    def doing_lines(self) -> list[str]:
        here = DescribeScene(self.scope, self._design)(DescribeSceneCommand(_GEN)).here
        assert here is not None
        return [line for line in _template(here.text).split("\n") if "いましていること" in line]


_TWO_FINDS_IN_THE_OFFICE = """    discoverables:
      folded_paper:
        found_text: 机の引き出しの奥に、折りたたんだ紙片があった。
        condition: { search_count_at_least: { who: actor, count: 1 } }
        when_found: { no_effect: null }
        finding: once_per_person
      key_ring:
        found_text: 帳簿棚の裏に、古い鍵束が落ちていた。
        condition: { search_count_at_least: { who: actor, count: 1 } }
        when_found: { no_effect: null }
        finding: once_per_person
"""


def _mine_village_with_two_finds_in_the_office(tmp_path: Path) -> WorldDesign:
    shutil.copytree(_MINE_VILLAGE.parent / "common", tmp_path / "common")
    text = _MINE_VILLAGE.read_text(encoding="utf-8")
    atmosphere = (
        "    atmosphere: { lighting: bright, temperature: cold, ambient_sound: 鐘の綱が風に揺れて柱をこする音 }\n"
    )
    assert text.count(atmosphere) == 1
    scenario = tmp_path / _MINE_VILLAGE.name
    scenario.write_text(text.replace(atmosphere, atmosphere + _TWO_FINDS_IN_THE_OFFICE), encoding="utf-8")
    return load_scenario(scenario).design


def _template(body: str | TextWithPeople) -> str:
    return body.template if isinstance(body, TextWithPeople) else body


def _noticed(described: ActionTakenForActor) -> str:
    assert described.noticed is not None and described.noticed.route == OwnAction()
    return _template(described.noticed.body)


def _succeeded_and_summary(described: ActionTakenForActor) -> tuple[bool, str | None]:
    taken = described.taken
    assert taken.call_id == "call_1"
    summary = taken.action_summary
    return taken.accepted, summary if summary is None or isinstance(summary, str) else summary.template


class TestDescribeActionTaken:
    """DescribeActionTaken が、世界の返事を、行動の返事 (ActionTaken) と、本人が知った観測 (経路 OwnAction) にすることを保証する。"""

    def test_done_interaction_becomes_a_successful_result_with_the_authors_text(
        self, mine_village: WorldDesign
    ) -> None:
        """ゲンが金庫を「1907」で開けると、返事は通ったで、本人が知った観測は作者が操作に書いた成功の文 (起動鍵だ…) になる。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("interact", target="金庫", how=_OPEN_SAFE, code="1907")

        assert _succeeded_and_summary(result) == (True, f"「金庫」で{_OPEN_SAFE}")
        assert "昇降機の起動鍵だ" in _noticed(result)

    @pytest.mark.parametrize("code", [" 1907 ", "\u30001907\n"])
    def test_safe_opens_with_the_number_written_with_surrounding_whitespace(
        self, mine_village: WorldDesign, code: str
    ) -> None:
        """ゲンが金庫の番号を前後に空白や改行を付けて「1907」と書いても、付けないときと同じく金庫が開き、起動鍵の成功の文を知る。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("interact", target="金庫", how=_OPEN_SAFE, code=code)

        assert _succeeded_and_summary(result) == (True, f"「金庫」で{_OPEN_SAFE}")
        assert "昇降機の起動鍵だ" in _noticed(result)

    def test_safe_number_of_only_whitespace_is_refused_as_nothing_written(self, mine_village: WorldDesign) -> None:
        """ゲンが金庫の番号に全角の空白と改行だけを書くと、行動は通らず、今までの空白だけのときと同じく、引数 code に書く文字が無かったと知らされる。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("interact", target="金庫", how=_OPEN_SAFE, code="\u3000\n")

        assert result.taken.accepted is False
        assert "「code」に書く文字が無かった。" in _noticed(result)

    def test_lighting_the_lamp_carried_gives_the_authors_text_for_the_lamp(self, mine_village: WorldDesign) -> None:
        """ゲンが持っているカンテラを灯すと、本文は、持ち物のカンテラの操作に作者が書いた成功の文になる。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("interact", target="カンテラ", how="油を足して灯す")

        assert _succeeded_and_summary(result) == (True, "「カンテラ」で油を足して灯す")
        assert _noticed(result).startswith("カンテラに油を足して火を入れた。")

    def test_built_in_action_has_its_summary_and_tells_nothing(self, mine_village: WorldDesign) -> None:
        """組み込みの行為 (待つ) では、要約は共通の部品に書いた「その場で待機した」で、行為の言い直しは本人に渡さない (観測が無い)。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("wait")

        assert _succeeded_and_summary(result) == (True, "その場で待機した")
        assert result.noticed is None

    def test_search_that_finds_nothing_tells_so_as_own_action(self, mine_village: WorldDesign) -> None:
        """見つかる物の無い事務所をゲンが探すと、要約は「この場所を探索した」で、本人が知った観測 (経路 OwnAction) は ja_default の「辺りを探したが、何も見つからなかった。」になる。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("explore")

        assert _succeeded_and_summary(result) == (True, "この場所を探索した")
        assert _noticed(result) == "辺りを探したが、何も見つからなかった。"

    def test_two_found_in_the_office_are_told_as_one_observation(self, tmp_path: Path) -> None:
        """事務所に紙片と鍵束を置いた廃坑の山村 v2 でゲンが探すと、本人が知った観測 (経路 OwnAction) は、2 つの found_text を宣言の順につないだ 1 行になる (#2387)。"""
        gen = _GenAndSayoAt(_mine_village_with_two_finds_in_the_office(tmp_path))

        result = gen.result_of("explore")

        assert _succeeded_and_summary(result) == (True, "この場所を探索した")
        assert _noticed(result) == "机の引き出しの奥に、折りたたんだ紙片があった。帳簿棚の裏に、古い鍵束が落ちていた。"

    def test_names_of_things_are_filled_into_the_summary_and_the_text(self, mine_village: WorldDesign) -> None:
        """ゲンが事務所から井戸へ移動を始めると、要約は古い run と同じ「「鉱山会社の事務所」から「井戸」へ向かって出発した」になり、「移動中」の言い直しは渡さない。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("travel_to", destination="井戸")

        assert _succeeded_and_summary(result) == (True, "「鉱山会社の事務所」から「井戸」へ向かって出発した")
        assert result.noticed is None

    def test_spoken_words_are_filled_into_the_summary_and_the_text(self, mine_village: WorldDesign) -> None:
        """ゲンがふつうの声で「誰かいるか」と話すと、要約は「あなたは言った: 「誰かいるか」」になり、「「誰かいるか」と言った。」の言い直しは渡さない。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("speak", reach="ふつうの声で話す", content="誰かいるか")

        assert _succeeded_and_summary(result) == (True, "あなたは言った: 「誰かいるか」")
        assert result.noticed is None

    def test_shouting_uses_the_text_for_shouting(self, mine_village: WorldDesign) -> None:
        """ゲンが「助けて」と叫ぶと、要約は「あなたは叫んだ: 「助けて」」になり、話すときの要約と分かれる。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("speak", reach="叫ぶ", content="助けて")

        assert _succeeded_and_summary(result) == (True, "あなたは叫んだ: 「助けて」")
        assert result.noticed is None

    def test_refused_action_becomes_a_failed_result_with_the_reason(self, mine_village: WorldDesign) -> None:
        """ゲンが金庫を「0000」で開けようとすると、返事は断られたで、本人が知った観測は作者の書いた断りの理由 (扉はびくともしなかった) になる。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("interact", target="金庫", how=_OPEN_SAFE, code="0000")

        assert _succeeded_and_summary(result) == (False, f"「金庫」で{_OPEN_SAFE}")
        assert "扉はびくともしなかった" in _noticed(result)

    def test_guidance_becomes_a_failed_result_with_the_guidance_text(self, mine_village: WorldDesign) -> None:
        """ゲンが無いツール名 fly を選ぶと、返事は断られたで、要約は選んだ名前 (「fly」を選んだ) になり、本人が知った観測は過去形の案内の文になる。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("fly")

        assert _succeeded_and_summary(result) == (False, "「fly」を選んだ")
        assert _noticed(result) == "「fly」という行動は無かった。"

    def test_taken_and_noticed_carry_the_current_time_and_tick(self, mine_village: WorldDesign) -> None:
        """1 日 48 tick で 0 時に始まる山村で 3 tick 経ってからゲンが金庫を開けると、返事と観測の時刻は「Day 1 深夜 1:30」、起きた順は tick 3 で、観測は本人に向けた本人についてのものになる。"""
        gen = _GenAndSayoAt(mine_village)
        gen.pass_ticks(3)

        result = gen.result_of("interact", target="金庫", how=_OPEN_SAFE, code="1907")

        noticed = result.noticed
        assert noticed is not None
        assert (noticed.subject_is_self, noticed.addressed_to_self) == (True, True)
        assert result.taken.time.display == noticed.time.display == "Day 1 深夜 1:30"
        assert result.taken.order == noticed.order == OccurrenceOrder(environment=_WORLD.value, value=3)

    def test_an_argument_not_taken_becomes_a_warning_told_to_the_actor(self, mine_village: WorldDesign) -> None:
        """ゲンがカンテラを灯す操作に「油」を書くと、行動は通り、使わなかった「油」の警告が本人の行為の経路 (OwnAction) の観測として、結果と同じ時刻・起きた順で 1 件渡る。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("interact", target="カンテラ", how="油を足して灯す", 油="燃料の缶")

        assert _succeeded_and_summary(result) == (True, "「カンテラ」で油を足して灯す")
        assert [(w.route, w.body, w.subject_is_self) for w in result.warnings] == [
            (OwnAction(), "「操作する」の「油を足して灯す」では「油」を指定できないので、使わなかった。", True)
        ]
        assert result.warnings[0].order == result.taken.order

    def test_an_action_with_only_what_it_takes_has_no_warning(self, mine_village: WorldDesign) -> None:
        """ゲンが引数を足さずにカンテラを灯すと、警告の観測は渡らない。"""
        gen = _GenAndSayoAt(mine_village)

        result = gen.result_of("interact", target="カンテラ", how="油を足して灯す")

        assert result.warnings == ()


class TestCableClues:
    """廃坑の山村 v2 で、籠の線が発電機につながることを、乗り場と下層の近道を探して見つけるケーブルの文から導けることを保証する (#2381)。"""

    @pytest.mark.parametrize(
        ("spot", "text"),
        [
            (
                SpotId("lift_landing"),
                "操作盤の裏を探ると、太い黒いケーブルが籠の吊り元から壁を這い、坑道の奥へ延びていた。",
            ),
            (
                SpotId("lower_shortcut"),
                "手でたどると、太いケーブルが低い天井沿いを這っていた。片方は乗り場のほうへ、もう片方は機械室のほうへ続いていた。",
            ),
        ],
        ids=["lift_landing", "lower_shortcut"],
    )
    def test_first_search_finds_the_cable(self, mine_village: WorldDesign, spot: SpotId, text: str) -> None:
        """乗り場と下層の近道をゲンが初めて探すと、本人が知った観測 (経路 OwnAction) は、その場所のケーブルの文になる。"""
        gen = _GenAndSayoAt(mine_village, spot)

        result = gen.result_of("explore")

        assert _noticed(result) == text

    def test_cable_is_found_once_per_person(self, mine_village: WorldDesign) -> None:
        """乗り場のケーブルを見つけたゲンが、探し終えてからもう一度探すと、ケーブルの文は出ず「何も見つからなかった」と知る。"""
        gen = _GenAndSayoAt(mine_village, SpotId("lift_landing"))
        gen.result_of("explore")
        gen.pass_ticks(3)

        result = gen.result_of("explore")

        assert _noticed(result) == "辺りを探したが、何も見つからなかった。"

    def test_cable_found_by_gen_is_still_found_by_sayo(self, mine_village: WorldDesign) -> None:
        """ゲンが乗り場のケーブルを見つけたあとでも、サヨが初めて探せば、サヨもケーブルの文を知る (1 人に 1 回)。"""
        gen = _GenAndSayoAt(mine_village, SpotId("lift_landing"))
        gen.result_of("explore")

        result = gen.result_of("explore", by=_SAYO)

        assert _noticed(result).startswith("操作盤の裏を探ると、太い黒いケーブルが")


class TestWhatGenIsDoing:
    """行為を始めると、その行為の進行形の文と終わる時刻が、行っているあいだだけ身体の状態の行に出ることを保証する。"""

    def test_searching_gen_sees_what_he_is_doing_until_when(self, mine_village: WorldDesign) -> None:
        """ゲンが探し始めると、場面に「  いましていること: この場所を探している (Day 1 深夜 1:30 ごろまで)」が出る。"""
        gen = _GenAndSayoAt(mine_village)

        gen.result_of("explore")

        assert gen.doing_lines() == ["  いましていること: この場所を探している (Day 1 深夜 1:30 ごろまで)"]

    def test_operation_is_written_with_its_target_and_display_label(self, mine_village: WorldDesign) -> None:
        """カンテラを灯している最中は、操作の表示名をそのまま入れた「「カンテラ」で「油を足して灯す」」が出る。"""
        gen = _GenAndSayoAt(mine_village)

        gen.result_of("interact", target="カンテラ", how="油を足して灯す")

        assert gen.doing_lines() == ["  いましていること: 「カンテラ」で「油を足して灯す」 (Day 1 深夜 1:00 ごろまで)"]

    def test_line_disappears_once_the_action_has_ended(self, mine_village: WorldDesign) -> None:
        """探すのが終わる 3 tick 後には、いましていることの行は出ない。2 tick 後にはまだ出る。"""
        gen = _GenAndSayoAt(mine_village)
        gen.result_of("explore")

        gen.pass_ticks(2)
        still = gen.doing_lines()
        gen.pass_ticks(1)

        assert still and gen.doing_lines() == []

    def test_waiting_adds_no_line(self, mine_village: WorldDesign) -> None:
        """時間のかからない待つを選んでも、いましていることの行は出ない。"""
        gen = _GenAndSayoAt(mine_village)

        gen.result_of("wait")

        assert gen.doing_lines() == []


class TestTellCurrentTime:
    """TellCurrentTime が、世界のいまの時刻を、観測と同じ何日目と時:分で答えることを保証する。"""

    def test_tells_the_day_and_clock_time(self, mine_village: WorldDesign) -> None:
        """1 日 48 tick で 0 時に始まる山村では、開いたばかりで「Day 1 深夜 0:00」、3 tick 経つと「Day 1 深夜 1:30」と答える。"""
        gen = _GenAndSayoAt(mine_village)
        at_opening = gen.tell_time(TellCurrentTimeCommand())

        gen.pass_ticks(3)

        assert at_opening.display == "Day 1 深夜 0:00"
        assert gen.tell_time(TellCurrentTimeCommand()).display == "Day 1 深夜 1:30"
