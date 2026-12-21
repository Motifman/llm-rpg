from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.being.application.names_for_people import text_naming_people
from ai_rpg_world.being.contract import AgentMove, JsonValue, Observation, TextWithPeople
from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.describe_action_taken import (
    DescribeActionTaken,
    DescribeActionTakenCommand,
)
from ai_rpg_world.game_world.application.describe_scene import DescribeScene, DescribeSceneCommand
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import (
    TakeChosenAction,
    TakeChosenActionCommand,
    TurnGuidance,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.person.life_state import WorldHappening
from ai_rpg_world.game_world.domain.value_object import Damage, DisplayName, PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.unwatched_for_tests import UNWATCHED

_MINE_VILLAGE = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_WORLD = WorldId("world")
_GEN, _HARU, _MIO, _SAYO = PersonId("gen"), PersonId("haru"), PersonId("mio"), PersonId("sayo")
_OFFICE = SpotId("company_office")
_DARK_SHAFT_BOTTOM = SpotId("north_shaft_bottom")
_REACHES_ALOUD = [("ふつうの声で話す", "言った"), ("叫ぶ", "叫んだ")]


@pytest.fixture(scope="module")
def mine_village() -> WorldDesign:
    return load_scenario(_MINE_VILLAGE).design


class _MineVillage:
    """廃坑の山村 v2 を開き、名前を付けた 4 人を、指定した場所に置く。ハルとゲンは互いの名前を知らない。"""

    def __init__(self, design: WorldDesign, placed: dict[PersonId, SpotId]) -> None:
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="mine_village_v2",
            scenario_hash="mine_village_v2",
            design=design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        distributor = CommittedEventsDistributor()
        self._scope = CommandScope(store, distributor)
        self._design = design
        self._placed = placed
        self._observations: list[tuple[PersonId, Observation]] = []
        deliver = DeliverPerception(
            self._scope,
            ObservationExit(_WORLD, design.day_night.declared(), design.clock_wording, self),
            PerceptionReportsReceived(),
        )
        self._scope.run(self._place)
        distributor.register_receiver(DeliverPerceptionOfCommittedEvents(self._scope, design, deliver))
        self._take = TakeChosenAction(self._scope, design, SettleWorldConditions(self._scope, design))
        self._describe = DescribeActionTaken(_WORLD, self._scope, design, design.day_night.declared())

    def receive(self, person: PersonId, observation: Observation) -> None:
        self._observations.append((person, observation))

    def _place(self, session: WorldSession) -> None:
        for person, name in ((_GEN, "ゲン"), (_HARU, "ハル"), (_MIO, "ミオ"), (_SAYO, "サヨ")):
            session.people_register().name(person, DisplayName(name))
        for person, spot in self._placed.items():
            session.aggregates().whereabouts().teleport(
                PersonBody(person), self._design.nouns.spot_of(spot), WorldTick(0)
            )

    def chooses(
        self, person: PersonId, tool_name: str, **arguments: JsonValue
    ) -> ActionDone | ActionRefused | TurnGuidance:
        return self._take(
            TakeChosenActionCommand(person, AgentMove(call_id="call", tool_name=tool_name, arguments=arguments))
        )

    def speaks(self, person: PersonId, **arguments: JsonValue) -> str | None:
        """話して、話し手がその行為について知ったことの観測の文を返す。"""
        reply = self.chooses(person, "speak", **arguments)
        noticed = self._describe(DescribeActionTakenCommand(reply, "call")).noticed
        return None if noticed is None else _read(noticed.body)

    def knock_down(self, person: PersonId) -> None:
        self._scope.run(
            lambda session: (
                session.aggregates()
                .vitals(person)
                .take_damage(Damage(999), WorldTick(0), WorldHappening(), happened=UNWATCHED)
            )
        )

    def handle_of(self, person: PersonId) -> int:
        return self._scope.run(lambda session: session.facts().people_register().handle_of(person).value)

    def let_time_pass(self, ticks: int) -> None:
        for _ in range(ticks):
            self._scope.run(lambda session: session.clock().advance(self._design.day_night))

    def scene_of(self, person: PersonId) -> list[str]:
        scene = DescribeScene(self._scope, self._design)(DescribeSceneCommand(person))
        assert scene.here is not None
        return _read(scene.here.text).splitlines()

    def what_reads(self, person: PersonId) -> list[str]:
        return [_read(observation.body) for receiver, observation in self._observations if receiver == person]


def _read(body: str | TextWithPeople) -> str:
    return text_naming_people(body) if isinstance(body, TextWithPeople) else body


class TestSpeakingAloudTowardSomeoneWhoLeft:
    """ふつうの声と叫ぶの to の相手が、同じ時刻に先に去っていたとき、to だけを外して話がその場に届き、話し手に理由が届くことを保証する (#2406)。"""

    @pytest.mark.parametrize(("reach", "said"), _REACHES_ALOUD, ids=["ordinary_voice", "shout"])
    def test_sayo_is_told_gen_had_left_and_says_it_to_those_present(
        self, mine_village: WorldDesign, reach: str, said: str
    ) -> None:
        """ゲンが事務所から出発した後に、サヨがゲンを to に選んで話すと、サヨには「ゲンはもう去っていたので、その場に向けて…」が届く。"""
        village = _MineVillage(mine_village, {_GEN: _OFFICE, _HARU: _OFFICE, _SAYO: _OFFICE})
        village.chooses(_GEN, "travel_to", destination="南の横坑口")

        noticed = village.speaks(_SAYO, reach=reach, to={"person": village.handle_of(_GEN)}, content="金庫は空だった")

        assert noticed == f"ゲンはもう去っていたので、その場に向けて{said}。"

    @pytest.mark.parametrize(("reach", "said"), _REACHES_ALOUD, ids=["ordinary_voice", "shout"])
    def test_haru_in_the_office_hears_it_as_said_to_no_one(
        self, mine_village: WorldDesign, reach: str, said: str
    ) -> None:
        """その場にいるハルには、相手を決めずに言った声 (「…が「金庫は空だった」と…」) として届き、「…に向かって」は付かない。"""
        village = _MineVillage(mine_village, {_GEN: _OFFICE, _HARU: _OFFICE, _SAYO: _OFFICE})
        village.chooses(_GEN, "travel_to", destination="南の横坑口")

        village.speaks(_SAYO, reach=reach, to={"person": village.handle_of(_GEN)}, content="金庫は空だった")

        assert f"綿入れを着込んだ若い娘が「金庫は空だった」と{said}。" in village.what_reads(_HARU)

    def test_gen_who_left_does_not_hear_it(self, mine_village: WorldDesign) -> None:
        """先に去ったゲンには、サヨのふつうの声は届かない。"""
        village = _MineVillage(mine_village, {_GEN: _OFFICE, _HARU: _OFFICE, _SAYO: _OFFICE})
        village.chooses(_GEN, "travel_to", destination="南の横坑口")

        village.speaks(
            _SAYO, reach="ふつうの声で話す", to={"person": village.handle_of(_GEN)}, content="金庫は空だった"
        )

        assert not any("金庫は空だった" in line for line in village.what_reads(_GEN))

    def test_haru_does_not_learn_gens_name_from_speech_whose_listener_was_left_out(
        self, mine_village: WorldDesign
    ) -> None:
        """to を外した話では、言葉にゲンの名前が入っていても、ハルは「…は、ゲンというらしい。」を読まない。"""
        village = _MineVillage(mine_village, {_GEN: _OFFICE, _HARU: _OFFICE, _SAYO: _OFFICE})
        village.chooses(_GEN, "travel_to", destination="南の横坑口")

        village.speaks(_SAYO, reach="ふつうの声で話す", to={"person": village.handle_of(_GEN)}, content="ゲン、待って")

        assert not any("というらしい" in line for line in village.what_reads(_HARU))


class TestSpeakingAloudTowardSomeoneUnseenInTheDark:
    """真っ暗な場所で to に名前を書いたとき、相手がいてもいなくても、to を外して話がその場に届き、話し手に見えなかったことが届くことを保証する (#2406)。"""

    @pytest.mark.parametrize(("reach", "said"), _REACHES_ALOUD, ids=["ordinary_voice", "shout"])
    def test_haru_is_told_mio_could_not_be_seen_when_he_writes_her_name(
        self, mine_village: WorldDesign, reach: str, said: str
    ) -> None:
        """真っ暗な北の竪坑の底で、ハルが to に「ミオ」と文字で書くと、ハルには「暗くてミオの姿は見えなかったので、その場に向けて…」が届く。"""
        village = _MineVillage(mine_village, {_HARU: _DARK_SHAFT_BOTTOM, _MIO: _DARK_SHAFT_BOTTOM})

        noticed = village.speaks(_HARU, reach=reach, to="ミオ", content="水門を見てくる")

        assert noticed == f"暗くてミオの姿は見えなかったので、その場に向けて{said}。"

    def test_mio_in_the_dark_hears_what_haru_said(self, mine_village: WorldDesign) -> None:
        """同じ暗がりにいるミオには、ハルの言葉が届く。"""
        village = _MineVillage(mine_village, {_HARU: _DARK_SHAFT_BOTTOM, _MIO: _DARK_SHAFT_BOTTOM})

        village.speaks(_HARU, reach="ふつうの声で話す", to="ミオ", content="水門を見てくる")

        assert any("「水門を見てくる」" in line for line in village.what_reads(_MIO))

    def test_haru_is_told_he_could_not_see_even_when_mio_is_not_there(self, mine_village: WorldDesign) -> None:
        """ミオがその場にいなくても、暗がりのハルには去ったかどうかは分からないので、見えなかったことだけが届く。"""
        village = _MineVillage(mine_village, {_HARU: _DARK_SHAFT_BOTTOM, _MIO: _OFFICE})

        noticed = village.speaks(_HARU, reach="ふつうの声で話す", to="ミオ", content="水門を見てくる")

        assert noticed == "暗くてミオの姿は見えなかったので、その場に向けて言った。"


class TestWhisperingToSomeoneNotInView:
    """ささやきの to の相手が選べないとき、ささやきは断られ、話し手に理由が届くことを保証する (#2406)。"""

    def test_whisper_to_gen_who_left_is_refused_with_the_reason(self, mine_village: WorldDesign) -> None:
        """ゲンが出発した後に、サヨがゲンにささやこうとすると断られ、「ゲンはもう去っていたので、ささやけなかった。」が届き、ハルには何も聞こえない。"""
        village = _MineVillage(mine_village, {_GEN: _OFFICE, _HARU: _OFFICE, _SAYO: _OFFICE})
        village.chooses(_GEN, "travel_to", destination="南の横坑口")

        noticed = village.speaks(_SAYO, reach="ささやく", to={"person": village.handle_of(_GEN)}, content="鍵が無い")

        assert noticed == "ゲンはもう去っていたので、ささやけなかった。"
        assert not any("鍵が無い" in line for line in village.what_reads(_HARU))


class TestSpeakingAloudTowardSomeoneNotFoundInTheLight:
    """明るい場所で、to に場面に見えていない人を文字で書いたとき、to を外して話が届き、話し手に見当たらなかったことが届くことを保証する (#2406)。"""

    def test_sayo_is_told_gen_was_not_found_when_she_writes_his_name(self, mine_village: WorldDesign) -> None:
        """ゲンがいない明るい事務所で、サヨが to に「ゲン」と文字で書くと、去ったとは言わず「ゲンは見当たらなかったので、その場に向けて言った。」が届く。"""
        village = _MineVillage(mine_village, {_HARU: _OFFICE, _SAYO: _OFFICE})

        noticed = village.speaks(_SAYO, reach="ふつうの声で話す", to="ゲン", content="お父さん")

        assert noticed == "ゲンは見当たらなかったので、その場に向けて言った。"

    def test_a_name_no_one_goes_by_is_not_written_back(self, mine_village: WorldDesign) -> None:
        """to に誰の名前でもない文字 (「ミノル」) を書くと、その文字は文に戻さず「相手は見当たらなかったので、その場に向けて言った。」が届く。"""
        village = _MineVillage(mine_village, {_HARU: _OFFICE, _SAYO: _OFFICE})

        noticed = village.speaks(_SAYO, reach="ふつうの声で話す", to="ミノル", content="誰かいるの")

        assert noticed == "相手は見当たらなかったので、その場に向けて言った。"

    def test_an_extra_argument_beside_a_listener_not_found_is_warned(self, mine_village: WorldDesign) -> None:
        """to に世界にいない人の印 (999) と、話すが取らない reason を書いてふつうの声で話すと、to を外して話が通り、reason を使わなかった警告も付く (#2456)。"""
        village = _MineVillage(mine_village, {_HARU: _OFFICE, _SAYO: _OFFICE})

        reply = village.chooses(
            _SAYO, "speak", reach="ふつうの声で話す", to={"person": 999}, content="誰かいるの", reason="心細い"
        )

        assert isinstance(reply, ActionDone)
        assert reply.warnings == ("「話す」では「reason」を指定できないので、使わなかった。",)

    def test_a_name_of_someone_who_can_be_chosen_is_still_refused(self, mine_village: WorldDesign) -> None:
        """ゲンが事務所にいて選べるのに、サヨが to に印ではなく「ゲン」と文字で書くと、to を外さずに断り、相手に選べるのはゲンで、to を省けば誰にも向けずに話せることを案内する。"""
        village = _MineVillage(mine_village, {_GEN: _OFFICE, _SAYO: _OFFICE})

        reply = village.chooses(_SAYO, "speak", reach="ふつうの声で話す", to="ゲン", content="お父さん")

        assert isinstance(reply, TurnGuidance) and isinstance(reply.text, TextWithPeople)
        assert text_naming_people(reply.text) == (
            "「相手」に選んだ人は選べなかった。「相手」に選べるのは「ゲン」 (to を省くと誰にも向けない)。"
        )

    def test_whispering_to_someone_lying_in_view_does_not_tell_that_the_listener_may_be_left_out(
        self, mine_village: WorldDesign
    ) -> None:
        """明るい事務所で倒れているゲンへ、ハルもいるところでサヨがささやこうとすると、相手に選べるのはハル (見た目で呼ぶ) だとだけ案内する。ささやきは相手を省けないので、省けるとは言わない。"""
        village = _MineVillage(mine_village, {_GEN: _OFFICE, _SAYO: _OFFICE, _HARU: _OFFICE})
        village.knock_down(_GEN)

        reply = village.chooses(
            _SAYO, "speak", reach="ささやく", to={"person": village.handle_of(_GEN)}, content="お父さん"
        )

        assert isinstance(reply, TurnGuidance) and isinstance(reply.text, TextWithPeople)
        assert text_naming_people(reply.text) == (
            "「相手」に選んだ人は選べなかった。「相手」に選べるのは「測量具を背負った年かさの男」。"
        )

    def test_a_handle_of_no_one_in_the_world_is_not_written_back(self, mine_village: WorldDesign) -> None:
        """to に世界にいない人の印 (999) を書いてふつうの声で話すと、番号を文に出さず「相手は見当たらなかったので、その場に向けて言った。」が届く。"""
        village = _MineVillage(mine_village, {_HARU: _OFFICE, _SAYO: _OFFICE})

        noticed = village.speaks(_SAYO, reach="ふつうの声で話す", to={"person": 999}, content="誰かいるの")

        assert noticed == "相手は見当たらなかったので、その場に向けて言った。"

    def test_someone_lying_in_view_is_not_left_out_and_still_refused(self, mine_village: WorldDesign) -> None:
        """明るい事務所で倒れているゲンを、サヨが印で to に書くと、場面に見えている人なので外さずに断り、相手に選べる人がいないことと、to を省けば誰にも向けずに話せることを案内する。"""
        village = _MineVillage(mine_village, {_GEN: _OFFICE, _SAYO: _OFFICE})
        village.knock_down(_GEN)

        reply = village.chooses(
            _SAYO, "speak", reach="ふつうの声で話す", to={"person": village.handle_of(_GEN)}, content="お父さん"
        )

        assert isinstance(reply, TurnGuidance)
        assert reply.text == "「相手」に選べるのは (なし) (to を省くと誰にも向けない)。"

    def test_a_handle_of_the_speaker_herself_is_not_taken_as_the_listener(self, mine_village: WorldDesign) -> None:
        """サヨが自分の印を to に書いても、自分を相手として名指さず「相手は見当たらなかったので、その場に向けて言った。」が届く。"""
        village = _MineVillage(mine_village, {_HARU: _OFFICE, _SAYO: _OFFICE})

        noticed = village.speaks(
            _SAYO, reach="ふつうの声で話す", to={"person": village.handle_of(_SAYO)}, content="私です"
        )

        assert noticed == "相手は見当たらなかったので、その場に向けて言った。"


class TestSpeakingTowardSomeoneSeenNextDoor:
    """to の相手が、見通せる通路の向こうに見えている人のとき、話し手に「去っていた」ではなく、どこにいるかが届くことを保証する (#2040)。"""

    def test_sayo_is_told_gen_is_in_the_smithy(self, mine_village: WorldDesign) -> None:
        """事務所のサヨが、開いた道の向こうの明るい鍛冶場に見えるゲンを to に選んで話すと、「ゲンは鍛冶場にいて、ここにはいないので、その場に向けて言った。」が届く。"""
        village = _MineVillage(mine_village, {_GEN: SpotId("smithy"), _SAYO: _OFFICE})

        noticed = village.speaks(
            _SAYO, reach="ふつうの声で話す", to={"person": village.handle_of(_GEN)}, content="金庫は空だった"
        )

        assert noticed == "ゲンは鍛冶場にいて、ここにはいないので、その場に向けて言った。"

    def test_whisper_to_gen_next_door_is_refused_with_where_he_is(self, mine_village: WorldDesign) -> None:
        """事務所のサヨが、鍛冶場に見えるゲンにささやこうとすると断られ、「ゲンは鍛冶場にいて、ここにはいないので、ささやけなかった。」が届く。"""
        village = _MineVillage(mine_village, {_GEN: SpotId("smithy"), _SAYO: _OFFICE})

        noticed = village.speaks(_SAYO, reach="ささやく", to={"person": village.handle_of(_GEN)}, content="鍵が無い")

        assert noticed == "ゲンは鍛冶場にいて、ここにはいないので、ささやけなかった。"

    def test_haru_in_the_dark_shaft_is_told_gen_is_at_the_shaft_head(self, mine_village: WorldDesign) -> None:
        """朝 (12 tick) に、暗い竪坑の底のハルが、梯子の向こうの明るい竪坑口に見分けて見えるゲンを to に選ぶと、「暗くて見えなかった」ではなく、ゲンが北の竪坑口にいることが届く。ハルはゲンの名前を知らないので見た目で呼ぶ。"""
        village = _MineVillage(mine_village, {_GEN: SpotId("north_shaft_head"), _HARU: _DARK_SHAFT_BOTTOM})
        village.let_time_pass(12)

        noticed = village.speaks(
            _HARU, reach="ふつうの声で話す", to={"person": village.handle_of(_GEN)}, content="下にいる"
        )

        assert noticed == "煤けた坑夫の上着を着た初老の男は北の竪坑口にいて、ここにはいないので、その場に向けて言った。"

    def test_sayo_is_told_where_gen_lies_when_he_has_fallen_next_door(self, mine_village: WorldDesign) -> None:
        """鍛冶場で倒れたゲンも、事務所のサヨの場面に「鍛冶場に、倒れているゲンが見える」と出て、話しかけると「ゲンは鍛冶場にいて、ここにはいない」が届く。"""
        village = _MineVillage(mine_village, {_GEN: SpotId("smithy"), _SAYO: _OFFICE})
        village.knock_down(_GEN)

        noticed = village.speaks(
            _SAYO, reach="ふつうの声で話す", to={"person": village.handle_of(_GEN)}, content="大丈夫か"
        )

        assert noticed == "ゲンは鍛冶場にいて、ここにはいないので、その場に向けて言った。"
        assert any("鍛冶場に、倒れているゲンが見える" in line for line in village.scene_of(_SAYO))
