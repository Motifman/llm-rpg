from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.being.application.names_for_people import text_naming_people
from ai_rpg_world.being.contract import AgentMove, FrozenJsonObject, JsonValue, TextWithPeople
from ai_rpg_world.eventing import DomainEvent
from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.stimulus_translator import StimulusTranslator
from ai_rpg_world.game_world.application.take_chosen_action import (
    TakeChosenAction,
    TakeChosenActionCommand,
    TurnGuidance,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.action_outcome_for_actor import UnsummarizedAction
from ai_rpg_world.game_world.domain.action.built_in_attempts import (
    IntroductionAttempt,
    ItemDropAttempt,
    SpeechAttempt,
)
from ai_rpg_world.game_world.domain.action.introduction_words import IntroductionWords, NoIntroductionWords
from ai_rpg_world.game_world.domain.action.speech import OrdinaryVoice, Shout, SpeechContent, Whisper
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.perception.sound_stimulus import Introduction, SoundStimulus, Voice
from ai_rpg_world.game_world.domain.person.life_state import WorldHappening
from ai_rpg_world.game_world.domain.value_object import (
    Count,
    Damage,
    DisplayName,
    ItemSpecId,
    PersonId,
    SpotId,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.domain.world_records.latest_actions import ActionAttemptFailedEvent, PersonActedEvent
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.busy_for_tests import busy_until

_MINE_VILLAGE = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
_WORLD = WorldId("world")
_GEN, _SAYO = PersonId("gen"), PersonId("sayo")
_OFFICE = SpotId("company_office")
_LIFT_LANDING = SpotId("lift_landing")
_OPEN_SAFE = "番号を合わせて金庫を開ける"


def _person(handle: int) -> FrozenJsonObject:
    return FrozenJsonObject({"person": handle})


@pytest.fixture(scope="module")
def mine_village() -> WorldDesign:
    return load_scenario(_MINE_VILLAGE).design


class _Office:
    """廃坑の山村 v2 を開き、ゲンとサヨが自分の名前で入って、鉱山会社の事務所へ移る。"""

    def __init__(self, design: WorldDesign) -> None:
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="mine_village_v2",
            scenario_hash="mine_village_v2",
            design=design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        self.events: list[DomainEvent] = []
        distributor = CommittedEventsDistributor()
        distributor.register_receiver(self)
        self.scope = CommandScope(store, distributor)
        self.design = design
        self.scope.run(self._move_to_office)
        self._take = TakeChosenAction(self.scope, design, SettleWorldConditions(self.scope, design))

    def receive(self, events: tuple[DomainEvent, ...]) -> None:
        self.events.extend(events)

    def _move_to_office(self, session: WorldSession) -> None:
        office = self.design.nouns.spot_of(_OFFICE)
        for person, name in ((_GEN, "ゲン"), (_SAYO, "サヨ")):
            session.people_register().name(person, DisplayName(name))
            session.aggregates().whereabouts().teleport(PersonBody(person), office, WorldTick(0))

    def gen_chooses(self, tool_name: str, **arguments: JsonValue) -> ActionDone | ActionRefused | TurnGuidance:
        move = AgentMove(call_id="call", tool_name=tool_name, arguments=arguments)
        return self._take(TakeChosenActionCommand(_GEN, move))

    def let_time_pass(self, ticks: int) -> None:
        for _ in range(ticks):
            self.scope.run(lambda session: session.clock().advance(self.design.day_night))

    def move_both_to(self, spot: SpotId) -> None:
        def move(session: WorldSession) -> None:
            for person in (_GEN, _SAYO):
                session.aggregates().whereabouts().teleport(
                    PersonBody(person), self.design.nouns.spot_of(spot), WorldTick(0)
                )

        self.scope.run(move)

    def let_gen_finish_acting(self) -> None:
        self.scope.run(lambda session: session.aggregates().vitals(_GEN).start_action(busy_until(WorldTick(0))))

    def sayo_falls_with_nothing(self) -> None:
        def fall(session: WorldSession) -> None:
            world = session.aggregates()
            for item in session.facts().inventory(_SAYO).items():
                world.inventory(_SAYO).give_up(item, WorldTick(0))
            world.vitals(_SAYO).take_damage(Damage(999), WorldTick(0), WorldHappening())

        self.scope.run(fall)

    def handle_of_sayo(self) -> int:
        return self.scope.run(lambda session: session.facts().people_register().handle_of(_SAYO).value)

    def items_of_gen(self, spec: str) -> tuple[ItemInstanceId, ...]:
        return self.scope.run(
            lambda session: tuple(
                item
                for item in session.facts().inventory(_GEN).items()
                if session.facts().item(item).spec_id == ItemSpecId(spec)
            )
        )

    def count_of_gen(self, spec: str) -> Count:
        return self.scope.run(lambda session: session.facts().inventory(_GEN).count_of(ItemSpecId(spec)))

    def voices(self) -> list[str]:
        return self.scope.run(
            lambda session: [
                stimulus.clear.template.template
                for event in self.events
                if isinstance(event, PersonActedEvent)
                for stimulus in StimulusTranslator().stimuli_of(event, self.design, session.facts())
                if isinstance(stimulus, SoundStimulus)
            ]
        )

    def introducers(self) -> list[PersonId]:
        return self.scope.run(
            lambda session: [
                revealed.speaker
                for event in self.events
                if isinstance(event, PersonActedEvent)
                for stimulus in StimulusTranslator().stimuli_of(event, self.design, session.facts())
                if isinstance(stimulus, SoundStimulus) and isinstance(stimulus.source, Voice)
                for revealed in stimulus.source.reveals_names
                if isinstance(revealed, Introduction)
            ]
        )

    def acted(self) -> list[object]:
        return [event.attempt for event in self.events if isinstance(event, PersonActedEvent)]

    def failed(self) -> list[ActionAttemptFailedEvent]:
        return [event for event in self.events if isinstance(event, ActionAttemptFailedEvent)]


class TestTakeChosenAction:
    """TakeChosenAction が、ゲンの選んだ行動を名前から行為の試みに戻して確定させ、戻せないものには案内を返すことを保証する。"""

    def test_opening_the_safe_with_the_right_code_takes_effect(self, mine_village: WorldDesign) -> None:
        """「金庫 / 番号を合わせて金庫を開ける / 1907」を選ぶと、物への操作として確定し、金庫が開いて起動鍵が手に入る。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("interact", target="金庫", how=_OPEN_SAFE, code="1907")

        assert isinstance(reply, ActionDone)
        assert office.count_of_gen("lift_key") == Count(1)

    def test_a_wrong_code_is_refused_and_the_reason_reaches_gen(self, mine_village: WorldDesign) -> None:
        """番号を間違えると断られ、作者の書いた理由の文が、返事と、本人に観測として届く失敗の出来事の両方に載る。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("interact", target="金庫", how=_OPEN_SAFE, code="0000")

        assert isinstance(reply, ActionRefused)
        [failed] = office.failed()
        assert failed.refusal == reply.refusal
        assert "扉はびくともしなかった" in str(reply.refusal.text)
        assert office.count_of_gen("lift_key") == Count(0)

    def test_an_unknown_tool_name_is_not_taken_and_guidance_is_returned(self, mine_village: WorldDesign) -> None:
        """行動の選択肢に無いツール名は確定せず、世界に何も起きないまま、その名前を挙げた案内が返る。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("fly_to", destination="井戸")

        assert reply == TurnGuidance(_GEN, "「fly_to」という行動は無かった。", "「fly_to」を選んだ", WorldTick(0))
        assert office.acted() == [] and office.failed() == []

    def test_a_destination_not_in_the_scene_is_not_taken_and_guidance_is_returned(
        self, mine_village: WorldDesign
    ) -> None:
        """場面に無い行き先は確定せず、選んだ名前を挙げて選べないことと、事務所から行き先に選べる場所を伝える案内が返る。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("travel_to", destination="北の坑道")

        assert reply == TurnGuidance(
            _GEN,
            "「北の坑道」は選べなかった。「行き先」に選べるのは「井戸」「鍛冶場」「南の横坑口」。",
            "「行く」で「北の坑道」を選んだ",
            WorldTick(0),
        )
        assert office.acted() == []

    def test_a_person_not_in_the_scene_is_guided_without_showing_the_handle(self, mine_village: WorldDesign) -> None:
        """世界にいない人の印にささやこうとすると確定せず、案内の文は相手が見当たらなかったことだけを伝え、印の番号を出さない (#2406)。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("speak", reach="ささやく", to=_person(999), content="聞こえるか")

        assert reply == TurnGuidance(
            _GEN, "相手は見当たらなかったので、ささやけなかった。", "「話す」で「ささやく」を選んだ", WorldTick(0)
        )

    def test_a_person_written_as_text_is_left_out_of_the_summary(self, mine_village: WorldDesign) -> None:
        """人の段に誰の名前でもない文字 ("3") を書いてささやこうとすると確定せず、[行動] の要約にも案内の文にもその文字を出さない (#2406)。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("speak", reach="ささやく", to="3", content="聞こえるか")

        assert reply == TurnGuidance(
            _GEN, "相手は見当たらなかったので、ささやけなかった。", "「話す」で「ささやく」を選んだ", WorldTick(0)
        )

    @pytest.mark.parametrize(
        ("reach", "voice", "heard", "summary_text"),
        [
            (
                "ふつうの声で話す",
                OrdinaryVoice(_SAYO),
                "{actor}が{target}に向かって「サヨ、こっちだ」と言った。",
                "あなたは「{target}」に向かって言った: 「サヨ、こっちだ」",
            ),
            (
                "叫ぶ",
                Shout(_SAYO),
                "{actor}が{target}に向かって「サヨ、こっちだ」と叫んだ。",
                "あなたは「{target}」に向かって叫んだ: 「サヨ、こっちだ」",
            ),
        ],
        ids=["ordinary_voice", "shout"],
    )
    def test_speaking_toward_sayo_names_her_as_the_one_spoken_to(
        self, mine_village: WorldDesign, reach: str, voice: OrdinaryVoice | Shout, heard: str, summary_text: str
    ) -> None:
        """ふつうの声でも叫ぶでも、サヨを to に選んで話すと、サヨに向かって言った声として確定し、聞き手には「…に向かって」の文で、本人の要約にも相手と中身が残る (#2384)。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("speak", reach=reach, to=_person(office.handle_of_sayo()), content="サヨ、こっちだ")

        assert isinstance(reply, ActionDone)
        assert office.acted() == [SpeechAttempt(_GEN, voice, SpeechContent("サヨ、こっちだ"))]
        assert office.voices() == [heard]
        summary = reply.outcome.summary
        assert not isinstance(summary, UnsummarizedAction)
        assert summary.template.template == summary_text

    def test_whispering_to_sayo_by_her_handle_takes_effect(self, mine_village: WorldDesign) -> None:
        """サヨを人の印で選んでささやくと、書いた中身のささやきとして確定する。"""
        office = _Office(mine_village)

        reply = office.gen_chooses(
            "speak", reach="ささやく", to=_person(office.handle_of_sayo()), content="番号を知っているか"
        )

        assert isinstance(reply, ActionDone)
        assert office.acted() == [SpeechAttempt(_GEN, Whisper(_SAYO), SpeechContent("番号を知っているか"))]

    def test_a_blank_code_is_guided_instead_of_taken(self, mine_village: WorldDesign) -> None:
        """番号を空白だけで書くと確定せず、シナリオが書いた「何を書くか」(金庫の番号) で、書く文字が無いことを伝える案内が返る。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("interact", target="金庫", how=_OPEN_SAFE, code="  ")

        assert reply == TurnGuidance(
            _GEN,
            "「金庫の番号」に書く文字が無かった。",
            f"「操作する」で「金庫」「{_OPEN_SAFE}」を選んだ",
            WorldTick(0),
        )

    def test_blank_speech_content_is_still_called_by_the_built_in_label(self, mine_village: WorldDesign) -> None:
        """話す行動の中身を空白だけで書くと、組み込みの行動の表示で「「中身」に書く文字が無かった。」と案内する。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("speak", reach="ふつうの声で話す", content="  ")

        assert isinstance(reply, TurnGuidance)
        assert reply.text == "「中身」に書く文字が無かった。"

    def test_an_item_with_the_same_name_as_others_is_taken_from_the_first_listed(
        self, mine_village: WorldDesign
    ) -> None:
        """3 つあるカンテラの油を置くと、世界が並べた順で先の 1 つが置かれる。"""
        office = _Office(mine_village)
        first = office.items_of_gen("lamp_oil")[0]

        reply = office.gen_chooses("drop_item", item="カンテラの油")

        assert isinstance(reply, ActionDone)
        assert [attempt.item for attempt in office.acted() if isinstance(attempt, ItemDropAttempt)] == [first]

    def test_inline_speech_is_spoken_in_an_ordinary_voice_before_the_main_action(
        self, mine_village: WorldDesign
    ) -> None:
        """待つ行動に一言を添えると、その一言がふつうの声の話す試みとして確定してから、待つことが確定する (#2690)。言わなかったとは伝えない (#2689)。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("wait", say_inline="少し休もう")

        assert isinstance(reply, ActionDone)
        assert [type(attempt).__name__ for attempt in office.acted()] == ["SpeechAttempt", "WaitAttempt"]
        assert office.acted()[0] == SpeechAttempt(_GEN, OrdinaryVoice(), SpeechContent("少し休もう"))
        assert reply.warnings == ()

    def test_holding_an_item_with_inline_speech_takes_effect_and_speaks(self, mine_village: WorldDesign) -> None:
        """カンテラを手に持つ行動に一言を添えると、一言がふつうの声の話す試みとして確定してから、手に持つことが確定する (#2377、#2690)。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("hold_item", item="カンテラ", say_inline="これで足もとを照らす")

        assert isinstance(reply, ActionDone)
        assert [type(attempt).__name__ for attempt in office.acted()] == ["SpeechAttempt", "HoldItemAttempt"]
        assert office.acted()[0] == SpeechAttempt(_GEN, OrdinaryVoice(), SpeechContent("これで足もとを照らす"))

    def test_putting_an_item_away_with_inline_speech_takes_effect_and_speaks(self, mine_village: WorldDesign) -> None:
        """手に持ったカンテラをしまう行動に一言を添えると、一言が話す試みとして確定してから、しまうことが確定する (#2377、#2690)。"""
        office = _Office(mine_village)
        assert isinstance(office.gen_chooses("hold_item", item="カンテラ"), ActionDone)
        office.let_gen_finish_acting()
        office.events.clear()

        reply = office.gen_chooses("put_away_item", item="カンテラ", say_inline="しまっておく")

        assert isinstance(reply, ActionDone)
        assert [type(attempt).__name__ for attempt in office.acted()] == ["SpeechAttempt", "PutAwayItemAttempt"]

    def test_choosing_to_wait_replies_done_that_was_waiting(self, mine_village: WorldDesign) -> None:
        """待つを選ぶと、確定した返事 ActionDone は待つことだったと答える。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("wait")

        assert isinstance(reply, ActionDone)
        assert reply.was_waiting() is True

    def test_waiting_with_inline_speech_still_replies_that_it_was_waiting(self, mine_village: WorldDesign) -> None:
        """待つに一言を添えても、返事は主の行為の ActionDone で、待つことだったと答える。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("wait", say_inline="少し休もう")

        assert isinstance(reply, ActionDone)
        assert reply.was_waiting() is True

    def test_opening_the_safe_replies_done_that_was_not_waiting(self, mine_village: WorldDesign) -> None:
        """金庫を開けると、確定した返事 ActionDone は待つことではなかったと答える。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("interact", target="金庫", how=_OPEN_SAFE, code="1907")

        assert isinstance(reply, ActionDone)
        assert reply.was_waiting() is False

    def test_inline_speech_is_still_spoken_when_the_main_action_is_refused(self, mine_village: WorldDesign) -> None:
        """主の行為が断られても、添えた一言は話す試みとして確定し、返事は主の行為の断りになる。一言は言えたので、言わなかったとは伝えない (#2689)。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("interact", target="金庫", how=_OPEN_SAFE, code="0000", say_inline="違ったか")

        assert isinstance(reply, ActionRefused)
        assert office.acted() == [SpeechAttempt(_GEN, OrdinaryVoice(), SpeechContent("違ったか"))]
        assert reply.warnings == ()

    def test_inline_speech_on_speaking_is_warned_and_the_content_is_spoken(self, mine_village: WorldDesign) -> None:
        """ゲンが話すに content「おい」と添える一言「待ってくれ」を書くと、話すは content の「おい」だけで確定し、一言は話さずに「「話す」では「say_inline」を指定できないので、使わなかった。」と警告する (#2459、run の _004 のサヨ)。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("speak", reach="ふつうの声で話す", content="おい", say_inline="待ってくれ")

        assert isinstance(reply, ActionDone)
        assert reply.warnings == ("「話す」では「say_inline」を指定できないので、使わなかった。",)
        assert office.acted() == [SpeechAttempt(_GEN, OrdinaryVoice(), SpeechContent("おい"))]

    def test_inline_speech_matching_a_destination_is_still_only_warned(self, mine_village: WorldDesign) -> None:
        """話すに添える一言を、行き先の候補と同じ「鍛冶場」と書いても、say_inline はほかの行動の段の名前ではないので取り違えとして断らず、話すは通って一言を使わなかったと警告する (#2459)。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("speak", reach="ふつうの声で話す", content="おい", say_inline="鍛冶場")

        assert isinstance(reply, ActionDone)
        assert reply.warnings == ("「話す」では「say_inline」を指定できないので、使わなかった。",)

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_blank_inline_speech_on_speaking_is_not_warned(self, mine_village: WorldDesign, blank: str) -> None:
        """話すに添える一言を空か空白だけで書いたときは、書かなかったのと同じなので、警告せずに話す。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("speak", reach="ふつうの声で話す", content="おい", say_inline=blank)

        assert isinstance(reply, ActionDone) and reply.warnings == ()

    def test_introducing_oneself_with_words_is_one_voice_carrying_the_words(self, mine_village: WorldDesign) -> None:
        """ゲンが一言「よろしく頼む」を添えて名乗ると、名乗りが 1 つだけ確定し (一言は別の話す試みにならない)、声は「{actor}が「よろしく頼む」と名乗った。」、本人の行動の要約は「名乗った: 「よろしく頼む」」になる (#2384)。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("introduce_self", say_inline="よろしく頼む")

        assert isinstance(reply, ActionDone)
        assert office.acted() == [IntroductionAttempt(_GEN, IntroductionWords(SpeechContent("よろしく頼む")))]
        assert office.voices() == ["{actor}が「よろしく頼む」と名乗った。"]
        assert reply.warnings == ()
        summary = reply.outcome.summary
        assert not isinstance(summary, UnsummarizedAction)
        assert summary.template.template == "名乗った: 「よろしく頼む」"

    def test_introducing_oneself_is_heard_as_gens_introduction(self, mine_village: WorldDesign) -> None:
        """ゲンが名乗ると、その声は、ゲンの名乗りとして聞き手に届く (聞き手が名前を知る手がかりになる、#2384)。"""
        office = _Office(mine_village)

        office.gen_chooses("introduce_self")

        assert office.introducers() == [_GEN]

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_blank_words_make_a_plain_introduction(self, mine_village: WorldDesign, blank: str) -> None:
        """名乗りの一言 (say_inline) に空の文字か空白だけを書くと、一言の無い名乗りとして確定する (#2384)。"""
        office = _Office(mine_village)

        office.gen_chooses("introduce_self", say_inline=blank)

        assert office.acted() == [IntroductionAttempt(_GEN, NoIntroductionWords())]

    def test_introducing_oneself_without_words_is_a_plain_introduction(self, mine_village: WorldDesign) -> None:
        """ゲンが一言を添えずに名乗ると、声は「{actor}が名乗った。」になり、本人の行動の要約は「名乗った」になる (#2384)。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("introduce_self")

        assert isinstance(reply, ActionDone)
        assert office.acted() == [IntroductionAttempt(_GEN, NoIntroductionWords())]
        assert office.voices() == ["{actor}が名乗った。"]
        summary = reply.outcome.summary
        assert not isinstance(summary, UnsummarizedAction)
        assert summary.template.template == "名乗った"

    def test_inline_speech_is_not_spoken_when_the_main_action_is_guided(self, mine_village: WorldDesign) -> None:
        """主の行為が案内になったときは、添えた一言も話す試みにならず、世界に何も起きない。案内の後ろに、誰にも言わなかったことが付き、一言が無ければ付かない (#2689)。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("travel_to", destination="北の坑道", say_inline="行ってくる")
        without_remark = office.gen_chooses("travel_to", destination="北の坑道")

        assert isinstance(reply, TurnGuidance) and isinstance(without_remark, TurnGuidance)
        assert reply.text == f"{without_remark.text}添えた一言は、誰にも言わなかった。"
        assert "一言" not in str(without_remark.text)
        assert office.acted() == [] and office.failed() == []

    def test_blank_inline_speech_is_treated_as_not_added(self, mine_village: WorldDesign) -> None:
        """空白だけの一言は添えなかったことになり、待つことだけが確定する。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("wait", say_inline="   ")

        assert isinstance(reply, ActionDone)
        assert [type(attempt).__name__ for attempt in office.acted()] == ["WaitAttempt"]

    def test_inline_speech_that_is_not_text_is_guided(self, mine_village: WorldDesign) -> None:
        """文字でない一言は確定せず、文字で書くよう伝える案内が返る。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("wait", say_inline=3)

        assert reply == TurnGuidance(_GEN, "添える一言が文字になっていなかった。", "「待つ」を選んだ", WorldTick(0))

    def test_a_choice_with_nothing_to_pick_is_guided(self, mine_village: WorldDesign) -> None:
        """事務所の床に何も落ちていないとき、拾うを選ぶと、選べるものが無いことを伝える案内が返る。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("pickup_item", item="ランプ")

        assert reply == TurnGuidance(_GEN, "「拾う」で選べるものは無かった。", "「拾う」を選んだ", WorldTick(0))

    def test_opening_the_safe_again_is_refused_because_it_is_already_open(self, mine_village: WorldDesign) -> None:
        """開いた金庫を番号でもう一度開けようとすると、いまはできない試みとして確定に回り、扉がもう開いていた理由で断られる。"""
        office = _Office(mine_village)
        office.gen_chooses("interact", target="金庫", how=_OPEN_SAFE, code="1907")
        office.let_gen_finish_acting()

        reply = office.gen_chooses("interact", target="金庫", how=_OPEN_SAFE, code="1907")

        assert isinstance(reply, ActionRefused)
        assert "金庫の扉はもう開いていた。中は空だった。" in str(reply.refusal.text)


class TestGuidanceListsWhatCouldBeChosen:
    """書いたものが選べる行動のどれにも当たらないとき、TakeChosenAction の案内が、外れた段で選べたもの・選ぶ道具・書ける引数を伝えることを保証する (#2408)。"""

    def test_a_destination_beyond_the_neighbours_lists_the_neighbours(self, mine_village: WorldDesign) -> None:
        """昇降機の乗り場から隣でない機械室へ行こうとすると、行き先に選べる隣の 2 か所が案内に並ぶ (#2235 の run の A)。"""
        office = _Office(mine_village)
        office.move_both_to(_LIFT_LANDING)

        reply = office.gen_chooses("travel_to", destination="機械室")

        assert isinstance(reply, TurnGuidance)
        assert reply.text == "「機械室」は選べなかった。「行き先」に選べるのは「下層の近道」「古い支柱の通路」。"

    def test_an_operation_of_another_tool_names_that_tool(self, mine_village: WorldDesign) -> None:
        """乗り場で「昇降機」に「籠に乗り込む」を操作しようとすると、籠に乗り込むのは区画に出入りする (set_sub_location) で選ぶと案内する (#2235 の run の B)。"""
        office = _Office(mine_village)
        office.move_both_to(_LIFT_LANDING)

        reply = office.gen_chooses("interact", target="昇降機", how="籠に乗り込む")

        assert isinstance(reply, TurnGuidance)
        assert reply.text == (
            "「昇降機」は選べなかった。「籠に乗り込む」は「操作する」ではなく「区画に出入りする」(set_sub_location) で選ぶ。"
        )

    def test_the_value_of_another_tool_in_the_failing_step_is_named_once(self, mine_village: WorldDesign) -> None:
        """外れた段に書いた値そのものがほかの道具の候補なら、「選べなかった」を重ねず、どの道具で選ぶかだけを案内する。"""
        office = _Office(mine_village)
        office.move_both_to(_LIFT_LANDING)

        reply = office.gen_chooses("interact", target="籠に乗り込む", how="籠に乗り込む")

        assert isinstance(reply, TurnGuidance)
        assert reply.text == "「籠に乗り込む」は「操作する」ではなく「区画に出入りする」(set_sub_location) で選ぶ。"

    def test_an_item_already_held_lists_the_items_that_can_be_held(self, mine_village: WorldDesign) -> None:
        """もう手に持っているカンテラをもう一度手に持とうとすると、品物に選べるのは手に持っていないカンテラの油だけだと案内する (#2235 の run の D)。"""
        office = _Office(mine_village)
        assert isinstance(office.gen_chooses("hold_item", item="カンテラ"), ActionDone)
        office.let_gen_finish_acting()

        reply = office.gen_chooses("hold_item", item="カンテラ")

        assert isinstance(reply, TurnGuidance)
        assert reply.text == "「カンテラ」は選べなかった。「品物」に選べるのは「カンテラの油」。"

    def test_a_wrong_operation_on_the_right_target_lists_only_its_operations(self, mine_village: WorldDesign) -> None:
        """金庫を正しく選んで、操作に金庫に無い「壊す」を書くと、ほかの相手の操作は並べず、金庫の操作だけを案内する。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("interact", target="金庫", how="壊す")

        assert isinstance(reply, TurnGuidance)
        assert reply.text == f"「壊す」は選べなかった。「操作」に選べるのは「{_OPEN_SAFE}」。"

    def test_a_step_with_no_candidates_says_none(self, mine_village: WorldDesign) -> None:
        """倒れて何も持たないサヨから「倒れた相手の持ち物を奪う」でカンテラを選ぶと、シナリオが書いた「何を書くか」で「奪う品の名前」に選べるのは (なし) と案内する。"""
        office = _Office(mine_village)
        office.sayo_falls_with_nothing()

        reply = office.gen_chooses(
            "interact", target=_person(office.handle_of_sayo()), how="倒れた相手の持ち物を奪う", item="カンテラ"
        )

        assert isinstance(reply, TurnGuidance)
        assert reply.text == "「カンテラ」は選べなかった。「奪う品の名前」に選べるのは (なし)。"

    def test_an_item_argument_not_written_as_a_name_is_called_by_what_the_scenario_writes(
        self, mine_village: WorldDesign
    ) -> None:
        """品物を選ぶシナリオの引数に名前の文字でない値を書くと、シナリオが書いた「何を書くか」(奪う品の名前) で、品物を名前で選んでいないことと選べる候補を案内する。"""
        office = _Office(mine_village)
        office.sayo_falls_with_nothing()

        reply = office.gen_chooses(
            "interact", target=_person(office.handle_of_sayo()), how="倒れた相手の持ち物を奪う", item=3
        )

        assert isinstance(reply, TurnGuidance)
        assert reply.text == "「奪う品の名前」の品物を名前で選んでいなかった。「奪う品の名前」に選べるのは (なし)。"

    def test_a_person_among_the_targets_is_called_by_the_name_gen_sees(self, mine_village: WorldDesign) -> None:
        """事務所に無い「机」を操作しようとすると、相手が物も人も含むと分かる言い方で、物の名前と、サヨを印の番号ではなくゲンに見えている呼び名で並べる。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("interact", target="机", how="調べる")

        assert isinstance(reply, TurnGuidance) and isinstance(reply.text, TextWithPeople)
        assert text_naming_people(reply.text) == (
            "「机」は選べなかった。「相手」(物も人も)に選べるのは「金庫」「事務机」「カンテラ」「サヨ」。"
        )

    def test_unsaid_remark_is_told_after_a_guide_that_names_people(self, mine_village: WorldDesign) -> None:
        """人の呼び名を並べる案内でも、一言を添えていれば、同じ案内の後ろに、誰にも言わなかったことが付く (#2689)。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("interact", target="机", how="調べる", say_inline="見てくれ")

        assert isinstance(reply, TurnGuidance) and isinstance(reply.text, TextWithPeople)
        assert text_naming_people(reply.text).endswith("「サヨ」。添えた一言は、誰にも言わなかった。")

    def test_spoken_words_that_match_another_choice_are_not_taken_for_it(self, mine_village: WorldDesign) -> None:
        """届け方に無い「大声」で、中身に行き先の名前「井戸」を話そうとすると、中身は自由に書く値なので「行く」へは案内せず、届け方に選べるものを並べる。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("speak", reach="大声", content="井戸")

        assert isinstance(reply, TurnGuidance)
        assert reply.text == "「大声」は選べなかった。「届け方」に選べるのは「ふつうの声で話す」「叫ぶ」「ささやく」。"

    def test_a_handle_written_as_the_target_is_called_a_person(self, mine_village: WorldDesign) -> None:
        """操作の相手に世界にいない人の印 (999) を書くと、物の候補が先に並んでいても「選んだ人」と言い、番号は文に戻さない。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("interact", target=_person(999), how="調べる")

        assert isinstance(reply, TurnGuidance) and isinstance(reply.text, TextWithPeople)
        assert text_naming_people(reply.text) == (
            "「相手」に選んだ人は選べなかった。「相手」(物も人も)に選べるのは「金庫」「事務机」「カンテラ」「サヨ」。"
        )


class TestAnActionWithArgumentsItDoesNotTakeIsTakenWithAWarning:
    """行動に要る引数がそろっていれば、TakeChosenAction が余計な引数を使わずに行動を通し、指定できないと本人に警告することを保証する (#2456)。"""

    def test_picking_a_pocket_with_an_item_named_is_taken_and_warned(self, mine_village: WorldDesign) -> None:
        """サヨの荷から何かを抜き取る操作に item に起動鍵を書くと、抜き取りが通り、item は指定できないので使わなかったと警告する (#2235 の run のサヨ)。"""
        office = _Office(mine_village)
        office.let_time_pass(3)

        reply = office.gen_chooses(
            "interact", target=_person(office.handle_of_sayo()), how="荷から何かを抜き取る", item="起動鍵"
        )

        assert isinstance(reply, ActionDone)
        assert reply.warnings == (
            "「操作する」の「荷から何かを抜き取る」では「item」を指定できないので、使わなかった。",
        )

    def test_lighting_the_lamp_with_the_fuel_can_named_lights_it_with_lamp_oil(self, mine_village: WorldDesign) -> None:
        """カンテラを油を足して灯す操作に「油」に燃料の缶を書くと、カンテラの油で灯り、「油」は指定できないので使わなかったと警告する (#2235 の run のハル)。"""
        office = _Office(mine_village)
        oil_before = office.count_of_gen("lamp_oil").value

        reply = office.gen_chooses("interact", target="カンテラ", how="油を足して灯す", 油="燃料の缶")

        assert isinstance(reply, ActionDone)
        assert reply.warnings == ("「操作する」の「油を足して灯す」では「油」を指定できないので、使わなかった。",)
        assert office.count_of_gen("lamp_oil") == Count(oil_before - 1)
        assert office.count_of_gen("lamp_flame") == Count(1)

    def test_every_argument_not_taken_is_named_in_one_warning(self, mine_village: WorldDesign) -> None:
        """待つ行動に reason と相手を書くと、待つが通り、指定できない 2 つを名前の順に 1 つの警告で言う。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("wait", reason="疲れた", 相手="サヨ")

        assert isinstance(reply, ActionDone)
        assert reply.warnings == ("「待つ」では「reason」「相手」を指定できないので、使わなかった。",)

    def test_an_action_refused_by_its_condition_still_carries_the_warning(self, mine_village: WorldDesign) -> None:
        """サヨの荷から一度抜き取った直後に、item を書いてもう一度抜き取ろうとすると、条件で断られた返事にも item の警告が付く。"""
        office = _Office(mine_village)
        first = office.gen_chooses("interact", target=_person(office.handle_of_sayo()), how="荷から何かを抜き取る")
        assert isinstance(first, ActionDone)

        reply = office.gen_chooses(
            "interact", target=_person(office.handle_of_sayo()), how="荷から何かを抜き取る", item="起動鍵"
        )

        assert isinstance(reply, ActionRefused)
        assert reply.warnings == (
            "「操作する」の「荷から何かを抜き取る」では「item」を指定できないので、使わなかった。",
        )

    def test_an_action_with_only_the_arguments_it_takes_has_no_warning(self, mine_village: WorldDesign) -> None:
        """金庫を番号で開ける操作に番号 (code) だけを書くと、警告は付かない。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("interact", target="金庫", how=_OPEN_SAFE, code="1907")

        assert isinstance(reply, ActionDone)
        assert reply.warnings == ()

    def test_a_blank_extra_argument_is_not_warned(self, mine_village: WorldDesign) -> None:
        """待つ行動に空白だけの reason を書いても、書かなかったのと同じで警告は付かない。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("wait", reason="  ")

        assert isinstance(reply, ActionDone)
        assert reply.warnings == ()

    def test_an_extra_argument_naming_a_choice_of_another_tool_is_refused(self, mine_village: WorldDesign) -> None:
        """待つ行動に、行くの段 destination で行き先の候補「井戸」を書くと、待つは通さず、井戸は行く (travel_to) で選ぶと案内する。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("wait", destination="井戸")

        assert reply == TurnGuidance(
            _GEN, "「井戸」は「待つ」ではなく「行く」(travel_to) で選ぶ。", "「待つ」を選んだ", WorldTick(0)
        )
        assert office.acted() == []

    def test_a_choice_of_another_tool_under_a_name_it_does_not_use_is_taken(self, mine_village: WorldDesign) -> None:
        """待つ行動の reason に、たまたま行き先の候補「井戸」を書いても、reason はほかの行動の段の名前ではないので、待つは通り、reason を使わなかったと警告する。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("wait", reason="井戸")

        assert isinstance(reply, ActionDone)
        assert reply.warnings == ("「待つ」では「reason」を指定できないので、使わなかった。",)

    def test_a_value_beside_the_operation_not_among_its_choices_is_still_refused(
        self, mine_village: WorldDesign
    ) -> None:
        """金庫を正しく選んで、操作に金庫に無い「壊す」を書き、余計な引数も添えると、通さずに金庫の操作を並べて断る。"""
        office = _Office(mine_village)

        reply = office.gen_chooses("interact", target="金庫", how="壊す", 道具="つるはし")

        assert isinstance(reply, TurnGuidance)
        assert reply.text == f"「壊す」は選べなかった。「操作」に選べるのは「{_OPEN_SAFE}」。"
        assert office.acted() == []
