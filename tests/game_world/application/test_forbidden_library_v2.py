"""禁書庫 v2 (data/scenarios/forbidden_library_v2.yaml) の沈黙錠・灯の弱まり・結末が、本物のシナリオで書いたとおりに動くことを保証する (#2468)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.being.contract import AgentMove, JsonValue, Observation, TextWithPeople
from ai_rpg_world.game_world.application.accept_world_time_passage import (
    AcceptWorldTimePassage,
    AcceptWorldTimePassageCommand,
)
from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.deliver_perception import DeliverPerception
from ai_rpg_world.game_world.application.deliver_perception_of_committed_events import (
    DeliverPerceptionOfCommittedEvents,
)
from ai_rpg_world.game_world.application.list_available_actions import (
    ListAvailableActions,
    ListAvailableActionsCommand,
)
from ai_rpg_world.game_world.application.observation_exit import ObservationExit
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import (
    SettleWorldConditions,
    SettleWorldConditionsCommand,
)
from ai_rpg_world.game_world.application.take_chosen_action import (
    TakeChosenAction,
    TakeChosenActionCommand,
    TurnGuidance,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.interaction_attempts import ObjectInteractionAttempt
from ai_rpg_world.game_world.domain.condition.settling_occasion import SettlingOccasion
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.person.person_outcomes import DeclaredOutcome
from ai_rpg_world.game_world.domain.value_object import DisplayName, PassageId, PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.busy_for_tests import busy_until
from tests.game_world.support.perception_reports import PerceptionReportsReceived
from tests.game_world.support.world_design_for_tests import clock_wording, half_hour_ticks_from_midnight

_FORBIDDEN_LIBRARY = Path(__file__).parents[3] / "data" / "scenarios" / "forbidden_library_v2.yaml"
_WORLD = WorldId("world")
_KAITO, _RIN = PersonId("kaito"), PersonId("rin")
_CHANT = {"target": "沈黙錠", "how": "三つの断片語を順に唱える"}
_TRUE_ORDER = ("サイラム・ドゥエ", "ヴェル・ノクト", "クライス・フィン")
_SHELF_ORDER = ("ヴェル・ノクト", "サイラム・ドゥエ", "クライス・フィン")
_UNSEALED_WORDS = ("サイラム・ドゥエン", "ヴェル・ノクタ", "クライス・フィント")
_SPOTS_BEFORE_DIMMING = {
    "entrance_hall": Lighting.DUSKY,
    "reading_room": Lighting.DUSKY,
    "card_index_room": Lighting.DUSKY,
    "shelf_a": Lighting.DUSKY,
    "shelf_b": Lighting.DUSKY,
    "shelf_c": Lighting.DUSKY,
    "decoding_room": Lighting.BRIGHT,
    "master_study": Lighting.BRIGHT,
}
_FIRST_DIMMING = {**_SPOTS_BEFORE_DIMMING, "decoding_room": Lighting.DUSKY, "master_study": Lighting.DUSKY}
_SECOND_DIMMING = {**_FIRST_DIMMING, "shelf_c": Lighting.DARK, "card_index_room": Lighting.DARK}
_LAST_DIMMING = {
    **_SECOND_DIMMING,
    "entrance_hall": Lighting.DARK,
    "reading_room": Lighting.DARK,
    "shelf_a": Lighting.DARK,
    "shelf_b": Lighting.DARK,
}


@pytest.fixture(scope="module")
def forbidden_library() -> WorldDesign:
    return load_scenario(_FORBIDDEN_LIBRARY).design


def _plain(text: str | TextWithPeople) -> str:
    return text.template if isinstance(text, TextWithPeople) else text


class _Observations:
    def __init__(self) -> None:
        self.by_person: dict[PersonId, list[Observation]] = {}

    def receive(self, person: PersonId, observation: Observation) -> None:
        self.by_person.setdefault(person, []).append(observation)

    def texts_of(self, person: PersonId) -> list[str]:
        return [_plain(observation.body) for observation in self.by_person.get(person, [])]


class _Library:
    """禁書庫 v2 を開き、人を決めた場所に置いて、行動を選ばせ、時間を進め、世界の様子を読む。"""

    def __init__(self, design: WorldDesign) -> None:
        store = SqliteWorldStore.create(
            ":memory:",
            world_id=_WORLD,
            scenario="forbidden_library_v2",
            scenario_hash="forbidden_library_v2",
            design=design,
            random=SeedableRandomSource(0),
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        distributor = CommittedEventsDistributor()
        self.scope = CommandScope(store, distributor)
        self.observations = _Observations()
        exit = ObservationExit(_WORLD, half_hour_ticks_from_midnight(), clock_wording(), self.observations)
        distributor.register_receiver(
            DeliverPerceptionOfCommittedEvents(
                self.scope, design, DeliverPerception(self.scope, exit, PerceptionReportsReceived())
            )
        )
        self.design = design
        self.scope.run(self._name_both)
        settle = SettleWorldConditions(self.scope, design)
        # 反応は前に見た真偽から変わったときだけ起きる。run では最初の行動のあとに一度落ち着かせているので、それに合わせる
        settle(SettleWorldConditionsCommand(SettlingOccasion.AFTER_COMMAND))
        self._take = TakeChosenAction(self.scope, design, settle)

    def _name_both(self, session: WorldSession) -> None:
        for person, name in ((_KAITO, "カイト"), (_RIN, "リン")):
            session.people_register().name(person, DisplayName(name))

    def put(self, person: PersonId, spot: str) -> None:
        self.scope.run(
            lambda session: (
                session.aggregates()
                .whereabouts()
                .teleport(PersonBody(person), self.design.nouns.spot_of(SpotId(spot)), session.clock().now())
            )
        )

    def chooses(
        self, person: PersonId, tool_name: str, **arguments: JsonValue
    ) -> ActionDone | ActionRefused | TurnGuidance:
        reply = self._take(
            TakeChosenActionCommand(person, AgentMove(call_id="call", tool_name=tool_name, arguments=arguments))
        )
        self.scope.run(lambda session: session.aggregates().vitals(person).start_action(busy_until(WorldTick(0))))
        return reply

    def chants(self, person: PersonId, words: tuple[str, str, str]) -> ActionDone | ActionRefused | TurnGuidance:
        first, second, third = words
        return self.chooses(person, "interact", **_CHANT, first_word=first, second_word=second, third_word=third)

    def let_time_pass_until(self, tick: int) -> None:
        while self.scope.run(lambda session: session.clock().now().value) < tick and not self.has_ended():
            AcceptWorldTimePassage(self.scope, self.design)(AcceptWorldTimePassageCommand())

    def forbidden_door_is_open(self) -> bool:
        door = self.design.nouns.passage_of(PassageId("forbidden_door"))
        return self.scope.run(lambda session: session.facts().passages().is_traversable(door))

    def lighting(self) -> dict[str, Lighting]:
        def read(session: WorldSession) -> dict[str, Lighting]:
            atmospheres = session.facts().atmospheres()
            return {
                spot.spot_id.value: atmospheres.atmosphere_of(spot).lighting for spot in self.design.nouns.all_spots()
            }

        return self.scope.run(read)

    def outcome_of(self, person: PersonId) -> str | None:
        outcome = self.scope.run(lambda session: session.facts().outcomes().outcome_of(person))
        return outcome.outcome.outcome_id.value if isinstance(outcome, DeclaredOutcome) else None

    def has_ended(self) -> bool:
        return self.scope.run(lambda session: session.ending().has_ended())

    def readable_objects(self, person: PersonId) -> set[str]:
        actions = ListAvailableActions(self.scope, self.design)(ListAvailableActionsCommand(person))
        return {
            action.attempt.obj.object_id.value
            for action in actions.actions
            if isinstance(action.attempt, ObjectInteractionAttempt)
        }


class TestCluesLiveInTheirOwnNotes:
    """二人の知識の違いは、それぞれが書き留めた物 (カイトの手記・リンの覚書) を読んで知ることを保証する。"""

    def test_rin_learns_the_seal_order_by_reading_her_own_notes(self, forbidden_library: WorldDesign) -> None:
        """閲覧室でリンが「リンの覚書」を読むと、印は月 → 水 → 星 の順で読むことと、印の無い本は空文であることが返る。"""
        library = _Library(forbidden_library)

        reply = library.chooses(_RIN, "interact", target="リンの覚書", how="覚書を読む")

        assert isinstance(reply, ActionDone)
        assert "『月 → 水 → 星』の順で読むのが正しい" in str(reply.outcome.noticed)
        assert "『空文』" in str(reply.outcome.noticed)

    def test_kaito_learns_he_must_collect_fragments_by_reading_his_own_notes(
        self, forbidden_library: WorldDesign
    ) -> None:
        """入口広間でカイトが「カイトの手記」を読むと、三つの断片語を正しい順で唱える必要があり、順は相方が知っていると返る。"""
        library = _Library(forbidden_library)

        reply = library.chooses(_KAITO, "interact", target="カイトの手記", how="手記を読む")

        assert isinstance(reply, ActionDone)
        assert "三つの『断片語』を正しい順で唱える必要がある" in str(reply.outcome.noticed)
        assert "相方ならその順序を知っているはず" in str(reply.outcome.noticed)


class TestSilenceLock:
    """沈黙錠は、断片語を 3 つ文字で書いて唱える 1 つの操作で、正しい語と順のときだけ禁書扉を開け、誤れば灯を 1 段早める。"""

    def test_true_words_in_seal_order_open_the_forbidden_door(self, forbidden_library: WorldDesign) -> None:
        """解読室でサイラム・ドゥエ → ヴェル・ノクト → クライス・フィン (月 → 水 → 星) と唱えると、禁書扉が開き、灯は弱まらない。"""
        library = _Library(forbidden_library)
        library.put(_KAITO, "decoding_room")

        reply = library.chants(_KAITO, _TRUE_ORDER)

        assert isinstance(reply, ActionDone)
        assert library.forbidden_door_is_open()
        assert library.lighting() == _SPOTS_BEFORE_DIMMING
        assert "沈黙錠が低く響き、奥の禁書扉が音もなく開いた。" in library.observations.texts_of(_KAITO)

    def test_true_words_wrapped_in_book_quotes_also_open_the_door(self, forbidden_library: WorldDesign) -> None:
        """本の文に出てくるとおり『』で囲んだ 3 語を、正しい順で唱えても禁書扉が開き、灯は弱まらない。"""
        library = _Library(forbidden_library)
        library.put(_KAITO, "decoding_room")

        library.chants(_KAITO, ("『サイラム・ドゥエ』", "『ヴェル・ノクト』", "『クライス・フィン』"))

        assert library.forbidden_door_is_open()
        assert library.lighting() == _SPOTS_BEFORE_DIMMING

    @pytest.mark.parametrize(
        ("words", "heard"),
        [
            (_SHELF_ORDER, "沈黙錠は冷たく沈黙したまま動かなかった。"),
            (_UNSEALED_WORDS, "沈黙錠は嘲るように軋み、何も起こらなかった。"),
        ],
    )
    def test_wrong_order_or_unsealed_words_keep_the_door_shut_and_dim_the_light_early(
        self, forbidden_library: WorldDesign, words: tuple[str, str, str], heard: str
    ) -> None:
        """書架の並び順 (A → B → C) や、印の無い本の 1 文字違いの語で唱えると、扉は閉じたまま、tick 0 のうちに解読室と書斎の灯が 1 段弱まり、本人に錠の様子が届く。"""
        library = _Library(forbidden_library)
        library.put(_KAITO, "decoding_room")

        reply = library.chants(_KAITO, words)

        assert isinstance(reply, ActionDone)
        assert not library.forbidden_door_is_open()
        assert library.lighting() == _FIRST_DIMMING
        assert any(text.startswith(heard) for text in library.observations.texts_of(_KAITO))

    def test_after_two_mistakes_the_first_timed_dimming_goes_one_stage_further(
        self, forbidden_library: WorldDesign
    ) -> None:
        """2 回唱え間違えたあと tick 30 になると、灯は 1 段目ではなく 3 段目まで弱まっている。"""
        library = _Library(forbidden_library)
        library.put(_KAITO, "decoding_room")
        library.chants(_KAITO, _SHELF_ORDER)
        library.chants(_KAITO, _UNSEALED_WORDS)

        library.let_time_pass_until(30)

        assert library.lighting() == _LAST_DIMMING

    def test_chanting_again_after_it_opened_is_refused(self, forbidden_library: WorldDesign) -> None:
        """錠が解けたあとにもう一度唱えようとすると、「もう解けていた」と断られ、灯は弱まらない。"""
        library = _Library(forbidden_library)
        library.put(_KAITO, "decoding_room")
        library.chants(_KAITO, _TRUE_ORDER)

        reply = library.chants(_KAITO, _SHELF_ORDER)

        assert isinstance(reply, ActionRefused)
        assert "沈黙錠はもう解けていた。" in str(reply.refusal.text)
        assert library.lighting() == _SPOTS_BEFORE_DIMMING


class TestLightFadesWithTime:
    """書庫の灯が、唱え間違えが無くても tick 30・50・65 に 1 段ずつ実際に暗くなることを保証する。"""

    @pytest.mark.parametrize(
        ("tick", "expected"),
        [(29, _SPOTS_BEFORE_DIMMING), (30, _FIRST_DIMMING), (50, _SECOND_DIMMING), (65, _LAST_DIMMING)],
    )
    def test_lighting_of_each_spot_at_tick(
        self, forbidden_library: WorldDesign, tick: int, expected: dict[str, Lighting]
    ) -> None:
        """tick 29 までは初めのまま、30 で解読室と書斎が薄暗く、50 で書架 C と目録室が暗く、65 で広間・閲覧室・書架 A・B も暗い。"""
        library = _Library(forbidden_library)

        library.let_time_pass_until(tick)

        assert library.lighting() == expected

    def test_everyone_is_told_at_tick_75_that_the_light_is_nearly_gone(self, forbidden_library: WorldDesign) -> None:
        """tick 74 までは届かず、tick 75 になると、どこにいても灯がもうすぐ尽きるという知らせが二人に届く。"""
        library = _Library(forbidden_library)
        library.put(_KAITO, "shelf_a")
        notice = "書庫のどこかで、最後のランプが細く鳴った。灯はもうすぐ尽きる。それまでに館長書斎へたどり着かなければならない。"

        library.let_time_pass_until(74)
        assert notice not in library.observations.texts_of(_KAITO)

        library.let_time_pass_until(75)

        assert notice in library.observations.texts_of(_KAITO)
        assert notice in library.observations.texts_of(_RIN)

    def test_books_in_the_dark_cannot_be_opened(self, forbidden_library: WorldDesign) -> None:
        """tick 65 で書架と閲覧室が暗くなると、書架 C の 3 冊は操作の候補から消え、閲覧室で読めるのは闇でも見える司書幽霊だけになる。"""
        library = _Library(forbidden_library)
        library.put(_KAITO, "shelf_c")
        library.put(_RIN, "reading_room")
        books = {"tome_c_target", "tome_c_harling", "tome_c_filler"}
        assert books <= library.readable_objects(_KAITO)

        library.let_time_pass_until(65)

        assert library.readable_objects(_KAITO) == set()
        assert library.readable_objects(_RIN) == {"librarian_ghost"}


class TestEnding:
    """二人とも館長書斎に着けば到達で、tick 80 までに着けなければ時間切れで、世界が終わることを保証する。"""

    def test_both_in_the_study_reach_it_and_the_world_ends(self, forbidden_library: WorldDesign) -> None:
        """錠を解いてカイトとリンが二人とも館長書斎へ移ると、二人の結末は館長書斎に到達になり、世界が終わる。"""
        library = _Library(forbidden_library)
        library.put(_KAITO, "decoding_room")
        library.put(_RIN, "decoding_room")
        library.chants(_KAITO, _TRUE_ORDER)

        library.chooses(_KAITO, "travel_to", destination="館長書斎")
        library.chooses(_RIN, "travel_to", destination="館長書斎")
        library.let_time_pass_until(2)

        assert (library.outcome_of(_KAITO), library.outcome_of(_RIN)) == ("reached_study", "reached_study")
        assert library.has_ended()

    def test_one_in_the_study_alone_does_not_end_the_world(self, forbidden_library: WorldDesign) -> None:
        """カイトだけが館長書斎にいてリンが解読室に残るあいだは、どちらの結末も決まらない。"""
        library = _Library(forbidden_library)
        library.put(_KAITO, "master_study")
        library.put(_RIN, "decoding_room")

        library.let_time_pass_until(2)

        assert (library.outcome_of(_KAITO), library.outcome_of(_RIN)) == (None, None)
        assert not library.has_ended()

    def test_both_arriving_at_tick_80_still_reach_the_study(self, forbidden_library: WorldDesign) -> None:
        """二人が tick 80 ちょうどに館長書斎に着くと、時間切れより先に到達が決まり、二人とも館長書斎に到達になる。"""
        library = _Library(forbidden_library)
        library.put(_KAITO, "decoding_room")
        library.put(_RIN, "decoding_room")
        library.chants(_KAITO, _TRUE_ORDER)
        library.let_time_pass_until(79)

        library.chooses(_KAITO, "travel_to", destination="館長書斎")
        library.chooses(_RIN, "travel_to", destination="館長書斎")
        library.let_time_pass_until(80)

        assert (library.outcome_of(_KAITO), library.outcome_of(_RIN)) == ("reached_study", "reached_study")

    def test_one_waiting_in_the_study_at_tick_80_is_lost_too(self, forbidden_library: WorldDesign) -> None:
        """カイトだけが館長書斎にいてリンが解読室のまま tick 80 になると、書斎のカイトも時間切れになる。"""
        library = _Library(forbidden_library)
        library.put(_KAITO, "master_study")
        library.put(_RIN, "decoding_room")

        library.let_time_pass_until(80)

        assert (library.outcome_of(_KAITO), library.outcome_of(_RIN)) == ("lost_in_the_dark", "lost_in_the_dark")

    def test_at_tick_80_everyone_not_in_the_study_is_lost_in_the_dark(self, forbidden_library: WorldDesign) -> None:
        """tick 79 までは誰の結末も決まらず、tick 80 になると二人とも時間切れになり、世界が終わる。"""
        library = _Library(forbidden_library)

        library.let_time_pass_until(79)
        assert (library.outcome_of(_KAITO), library.has_ended()) == (None, False)

        library.let_time_pass_until(80)

        assert (library.outcome_of(_KAITO), library.outcome_of(_RIN)) == ("lost_in_the_dark", "lost_in_the_dark")
        assert library.has_ended()
