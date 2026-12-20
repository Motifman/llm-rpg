from __future__ import annotations

from dataclasses import dataclass, replace
from typing import final

import pytest

from ai_rpg_world.eventing import DomainEvent, new_event_stamp
from ai_rpg_world.game_world.application.stimulus_translator import StimulusTranslator, UntranslatedEventKindError
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.action_arguments import ChosenArguments
from ai_rpg_world.game_world.domain.action.action_attempt import ActionAttempt
from ai_rpg_world.game_world.domain.action.action_refusal import ActionRefusal, PreconditionRefusal, WorldStateRefusal
from ai_rpg_world.game_world.domain.action.built_in_attempts import (
    EnterSectionAttempt,
    GroundItemPickupAttempt,
    ItemHandOverAttempt,
    LeaveSectionAttempt,
    SpeechAttempt,
    TendAttempt,
    TravelAttempt,
    WaitAttempt,
)
from ai_rpg_world.game_world.domain.action.common_rule_refusal import Busy, CommonRuleRefusal
from ai_rpg_world.game_world.domain.action.interaction_attempts import (
    CarriedItemInteractionAttempt,
    ObjectInteractionAttempt,
    PersonInteractionAttempt,
    SomeoneInTheDark,
)
from ai_rpg_world.game_world.domain.action.manner import Openly, Stealthily
from ai_rpg_world.game_world.domain.action.refusal_code import NoRefusal, RefusalCode
from ai_rpg_world.game_world.domain.action.speech import OrdinaryVoice, SpeechContent, Whisper
from ai_rpg_world.game_world.domain.action.wait_reason import NoReason
from ai_rpg_world.game_world.domain.condition.condition import HiddenFailure
from ai_rpg_world.game_world.domain.condition.condition_path import ConditionPath
from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.no_announcement import NoAnnouncement
from ai_rpg_world.game_world.domain.declaration.progress import OutcomeDeclaration
from ai_rpg_world.game_world.domain.declaration.time_and_weather import (
    DayNightDeclaration,
    DayPhaseDeclaration,
    DayPhaseName,
    TimeOfDay,
)
from ai_rpg_world.game_world.domain.declaration.time_and_weather.everyone_awake import EveryoneAwake
from ai_rpg_world.game_world.domain.declaration.verb import (
    AnnouncementTo,
    HappeningDeclaration,
    ItemInteractionDeclaration,
    NoFailureWitness,
    NoNotice,
    NoticedOnWaking,
    ObjectInteractionDeclaration,
    PerceptionDeclaration,
    SightAt,
    SightTextsDeclaration,
    SoundFrom,
)
from ai_rpg_world.game_world.domain.declaration.verb.happening_notice import HappeningNotice
from ai_rpg_world.game_world.domain.declaration.verb.seen_arriving import SeenArriving
from ai_rpg_world.game_world.domain.declaration.verb.sound_declaration import SoundDeclaration
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.exception.perception_exception import (
    PerceivedItemSpecNotGivenException,
    PerceptionTargetNotGivenException,
)
from ai_rpg_world.game_world.domain.exception.world_design_exception import UndeclaredVerbException
from ai_rpg_world.game_world.domain.objects_and_items.item import ItemRanOutEvent
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.objects_and_items.where_item_was import CarriedBy, LyingAt
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception import (
    AnnouncementStimulus,
    Background,
    BodilyStimulus,
    Noise,
    Notable,
    NoTarget,
    NotNoticedLater,
    NotSeenInDim,
    NotSeenWithoutActor,
    NotWhispered,
    SightStimulus,
    SightTarget,
    SoundStimulus,
    Voice,
)
from ai_rpg_world.game_world.domain.perception.own_action_completion import OwnActionCompletion
from ai_rpg_world.game_world.domain.perception.people_present import PeopleWhoWereThere
from ai_rpg_world.game_world.domain.perception.sound_stimulus import NameInWords
from ai_rpg_world.game_world.domain.perception.stimulus import Stimulus
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.person import (
    DeclaredOutcome,
    Died,
    NoPreviousStatusEffect,
    Outcome,
    PersonOutcomeDecidedEvent,
    PersonVitals,
    StatusEffect,
    StatusEffectAddedEvent,
    StatusEffectExpiredEvent,
)
from ai_rpg_world.game_world.domain.person.life_state import WorldHappening
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.rules.tend_rule import TendRule
from ai_rpg_world.game_world.domain.sound.loudness import Loudness
from ai_rpg_world.game_world.domain.value_object import (
    Damage,
    DisplayName,
    HitPoints,
    InteractionId,
    ItemSpecId,
    ObjectId,
    OutcomeId,
    PassageId,
    PersonId,
    Rate,
    SpotId,
    Ticks,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.value_object.happening_id import HappeningId
from ai_rpg_world.game_world.domain.whereabouts import (
    AtSpot,
    CameThrough,
    DepartedPerson,
    NotAtSpot,
    NotSeenArriving,
    Occupant,
    OccupantEnteredSpotEvent,
    OpenArea,
    PersonBody,
    Teleported,
)
from ai_rpg_world.game_world.domain.world_progress.world_clock import TimeOfDayChangedEvent, WorldTickAdvancedEvent
from ai_rpg_world.game_world.domain.world_records import (
    ActionAttemptFailedEvent,
    HappeningFiredEvent,
    JointActionCompletedEvent,
    JointActionTimedOutEvent,
    PersonActedEvent,
)
from tests.game_world.domain.effect._builders import vitals
from tests.game_world.support.facts_not_read import FACTS_NOT_READ
from tests.game_world.support.joint_actions_for_tests import both_levers, levers_at, pushing
from tests.game_world.support.status_effects_for_tests import status_effect
from tests.game_world.support.verb_declarations_for_tests import lever_pulled_quietly, pull_lever, seen_clearly_only
from tests.game_world.support.verb_parts_for_tests import AlwaysHolds, ChangesNothing
from tests.game_world.support.world_design_for_tests import (
    access_to,
    built_in_action_perceptions,
    compose_world,
    item_spec,
    lasting,
    nouns,
    obj,
    passage,
    section,
    spot,
)
from tests.game_world.support.world_in_memory import world_in_memory
from tests.game_world.support.world_rules_for_tests import world_rules_for_tests

_WORLD = WorldId("mine_village")
_HAL = PersonId("hal")
_NOW = WorldTick(4)


def _translated(event: DomainEvent, design: WorldDesign, facts: WorldFacts = FACTS_NOT_READ) -> tuple[Stimulus, ...]:
    return StimulusTranslator().stimuli_of(event, design, facts)


_LANTERN = ItemSpecId("lantern")
_RAN_OUT = "カンテラの灯が燃え尽きた。"


def _design() -> WorldDesign:
    perceptions = built_in_action_perceptions()
    arrival = replace(
        lever_pulled_quietly(),
        witness=SightTextsDeclaration(
            clear=TextWithUnassignedPeople("{actor}が「{origin}」から〈{passage}〉を通って{destination}にやってきた。"),
            dim=NotSeenInDim(),
            unseen_actor=NotSeenWithoutActor(),
            noticed_later=NotNoticedLater(),
        ),
    )
    plaza = replace(spot("plaza"), name=DisplayName("広場"))
    lantern = replace(item_spec("lantern"), lasts=lasting(3, _RAN_OUT))
    return compose_world(
        nouns(spots=(plaza, spot("well")), passages=(passage("street", ("plaza", "well")),), item_specs=(lantern,)),
        built_in_action_perceptions_=replace(perceptions, arrival=arrival),
    )


def _entered(origin: CameThrough | Teleported) -> OccupantEnteredSpotEvent:
    return OccupantEnteredSpotEvent(
        **new_event_stamp(), world_id=_WORLD, occupant=PersonBody(_HAL), spot=SpotId("well"), origin=origin, at=_NOW
    )


def _ran_out(where: CarriedBy | LyingAt) -> ItemRanOutEvent:
    return ItemRanOutEvent(
        **new_event_stamp(), item=ItemInstanceId("lantern_1"), spec_id=_LANTERN, where=where, at=_NOW
    )


@final
@dataclass(frozen=True, kw_only=True)
class _EventNobodyClassified(DomainEvent):
    pass


class TestStimulusTranslatorArrival:
    """StimulusTranslator が、場所に着いたイベントを、シナリオの arrival の文の刺激に変えることを保証する。"""

    def test_walking_in_becomes_the_arrival_sight_at_the_spot(self) -> None:
        """ハルが広場から通りを通って井戸に着くと、ハル自身には届けない井戸の見える刺激ができ、文は古い run と同じ「{actor}が「広場」から〈通り〉を通って井戸にやってきた。」の形でハルを指す。"""
        [completion, stimulus] = _translated(_entered(CameThrough(SpotId("plaza"), PassageId("street"))), _design())

        assert isinstance(completion, OwnActionCompletion) and isinstance(stimulus, SightStimulus)
        assert stimulus.withheld_from == frozenset({_HAL})
        assert {completion.delivery_rank().kind, stimulus.kind} == {StimulusKindInDeliveryOrder.PERSON_WALKED_IN}
        assert (stimulus.where, stimulus.witness.clear.template.template, dict(stimulus.witness.clear.people)) == (
            SpotId("well"),
            "{actor}が「広場」から〈street の通路〉を通ってwellにやってきた。",
            {"actor": _HAL},
        )

    def test_walking_in_tells_the_arriver_where_it_arrived(self) -> None:
        """ハルが広場から井戸に着くと、ハルにだけ、着いた本人が知る文「「well」に着いた。」が届く刺激ができる。"""
        completion = _translated(_entered(CameThrough(SpotId("plaza"), PassageId("street"))), _design())[0]

        assert isinstance(completion, OwnActionCompletion)
        assert (completion.person, completion.text.template.template) == (_HAL, "「well」に着いた。")

    def test_teleporting_in_makes_no_stimulus(self) -> None:
        """見え方を書かない teleport (NotSeenArriving) で、生きて動けるハルが井戸に着いたときは、刺激を作らない。"""
        assert _translated(_entered(Teleported(NotSeenArriving())), _design(), _facts_with_hal("alive")) == ()


def _hal(life: str) -> PersonVitals:
    hal = vitals(_HAL, hp=1)
    if life == "alive":
        return hal
    hal.take_damage(Damage(1), WorldTick(0), WorldHappening())
    if life == "dead":
        hal.pass_time(
            WorldTick(100),
            world_rules_for_tests().death,
            world_rules_for_tests().hunger,
            world_rules_for_tests().fatigue,
            travelled=False,
        )
    return hal


def _facts_with_hal(life: str) -> WorldFacts:
    return world_in_memory(world=_WORLD, people=(_HAL,), spots=(spot("well"),), vitals=(_hal(life),)).facts()


_CRAWLED_OUT = SeenArriving(
    replace(lever_pulled_quietly(), witness=seen_clearly_only("{actor}が井戸から這い出してきた。"))
)


class TestStimulusTranslatorTeleportedArrival:
    """StimulusTranslator が、作者の書いた着いたところの見え方を、自分で動ける人が瞬間移動したときだけ刺激に変えることを保証する (D2487)。"""

    def test_living_person_teleported_in_is_seen_arriving(self) -> None:
        """生きて動けるハルが見え方つきで井戸に瞬間移動すると、書いた文の見える刺激が 1 つできる。"""
        [sight] = _translated(_entered(Teleported(_CRAWLED_OUT)), _design(), _facts_with_hal("alive"))

        assert isinstance(sight, SightStimulus)
        assert (sight.witness.clear.template.template, sight.kind) == (
            "{actor}が井戸から這い出してきた。",
            StimulusKindInDeliveryOrder.PERSON_TELEPORTED_IN,
        )

    @pytest.mark.parametrize("life", ["fallen", "dead"])
    def test_body_teleported_in_is_not_seen_arriving(self, life: str) -> None:
        """倒れているか死んでいるハルの体が見え方つきで井戸に移されても、這い出してきたのは嘘になるので刺激を作らない。"""
        assert _translated(_entered(Teleported(_CRAWLED_OUT)), _design(), _facts_with_hal(life)) == ()

    def test_departed_person_teleported_in_is_not_seen_arriving(self) -> None:
        """去った人として動くハルが見え方つきで井戸に移されても、刺激を作らない。"""
        event = replace(_entered(Teleported(_CRAWLED_OUT)), occupant=DepartedPerson(_HAL))

        assert _translated(event, _design(), _facts_with_hal("dead")) == ()


def _bitten(
    replaced: StatusEffect | NoPreviousStatusEffect = NoPreviousStatusEffect(), felt: bool = True
) -> StatusEffectAddedEvent:
    return StatusEffectAddedEvent(
        **new_event_stamp(),
        person=_HAL,
        effect=status_effect("venom", expires_at=9),
        replaced=replaced,
        felt=felt,
    )


def _healed_by_time(felt: bool = True) -> StatusEffectExpiredEvent:
    return StatusEffectExpiredEvent(
        **new_event_stamp(), person=_HAL, effect=status_effect("venom", expires_at=9), felt=felt
    )


class TestStimulusTranslatorStatusEffects:
    """StimulusTranslator が、状態の始まりと終わりを、自分の具合を感じられる本人だけの体の刺激に変えることを保証する (D2014)。"""

    def test_beginning_is_a_notable_bodily_stimulus(self) -> None:
        """動けるハルに毒が付くと、始まりの文の目立つ体の刺激がハルに 1 つできる。"""
        [began] = _translated(_bitten(), _design(), _facts_with_hal("alive"))

        assert isinstance(began, BodilyStimulus)
        assert (began.person, began.text.template.template, began.salience, began.kind) == (
            _HAL,
            "venom が始まった。",
            Notable(),
            StimulusKindInDeliveryOrder.STATUS_EFFECT_BEGAN,
        )

    def test_end_is_a_background_bodily_stimulus(self) -> None:
        """動けるハルの毒が期限で終わると、終わりの文の目立たない体の刺激がハルに 1 つできる。"""
        [ended] = _translated(_healed_by_time(), _design(), _facts_with_hal("alive"))

        assert isinstance(ended, BodilyStimulus)
        assert (ended.person, ended.text.template.template, ended.salience, ended.kind) == (
            _HAL,
            "venom が終わった。",
            Background(),
            StimulusKindInDeliveryOrder.STATUS_EFFECT_ENDED,
        )

    def test_extending_it_makes_no_stimulus(self) -> None:
        """もうかかっている毒の期限が延びただけなら、始まりの文を繰り返さない。"""
        extended = _bitten(replaced=status_effect("venom", expires_at=5))

        assert _translated(extended, _design()) == ()

    def test_what_was_not_felt_when_it_happened_makes_no_stimulus(self) -> None:
        """起きたときにハルが感じられなかった始まりと終わりは、刺激にならない。"""
        assert _translated(_bitten(felt=False), _design()) == ()
        assert _translated(_healed_by_time(felt=False), _design()) == ()


class TestStimulusTranslatorItemRanOut:
    """StimulusTranslator が、品物の時間切れを、品物の種類の Lasts.ended_text の刺激に変えることを保証する。"""

    def test_lantern_carried_by_hal_becomes_a_bodily_stimulus_to_hal(self) -> None:
        """ハルが持っていたカンテラの時間が切れると、ハル本人の体の刺激が 1 つでき、文は ended_text になる。"""
        [stimulus] = _translated(_ran_out(CarriedBy(_HAL)), _design())

        assert isinstance(stimulus, BodilyStimulus)
        assert (stimulus.person, stimulus.text.template.template, stimulus.at) == (_HAL, _RAN_OUT, _NOW)

    def test_lantern_lying_at_the_well_becomes_a_sight_stimulus_there(self) -> None:
        """井戸の地面にあったカンテラの時間が切れると、井戸の見える刺激が 1 つでき、文は ended_text になる。"""
        [stimulus] = _translated(_ran_out(LyingAt(SpotId("well"))), _design())

        assert isinstance(stimulus, SightStimulus)
        assert (stimulus.where, stimulus.witness.clear.template.template) == (SpotId("well"), _RAN_OUT)


class TestStimulusTranslatorEventKinds:
    """StimulusTranslator が、知覚に出さない一覧の種類を空にし、どちらにも無い種類を断ることを保証する。"""

    def test_kind_listed_as_not_perceived_makes_no_stimulus(self) -> None:
        """知覚に出さない一覧にある時計の進んだイベントは、刺激を作らない。"""
        event = WorldTickAdvancedEvent(**new_event_stamp(), world_id=_WORLD, before=WorldTick(3), after=_NOW)

        assert _translated(event, _design()) == ()

    def test_kind_neither_translated_nor_listed_is_refused(self) -> None:
        """変換も無く、知覚に出さない一覧にも無い種類のイベントを渡すと UntranslatedEventKindError を投げ、種類の名前を添える。"""
        with pytest.raises(UntranslatedEventKindError, match="_EventNobodyClassified"):
            _translated(_EventNobodyClassified(**new_event_stamp()), _design())


_MINA = PersonId("mina")
_PICKAXE = ItemInstanceId("pickaxe_1")
_ROPE = ItemInstanceId("rope_1")
_CAGE = section("cage", "well")


def _seen(clear: str, target: str | None = None) -> PerceptionDeclaration:
    declared = replace(lever_pulled_quietly(), witness=seen_clearly_only(clear))
    return declared if target is None else replace(declared, target=seen_clearly_only(target))


def _voice(clear: str) -> PerceptionDeclaration:
    return replace(
        _seen("{actor}が口を動かした。"),
        sound=SoundDeclaration(
            loudness=Loudness.NORMAL,
            clear=TextWithUnassignedPeople(clear),
            muffled=TextWithUnassignedPeople("誰かの声がした。"),
        ),
    )


def _acts_design(failure_witness: bool = False) -> WorldDesign:
    perceptions = built_in_action_perceptions()
    tend = replace(
        _seen("{actor}が{target}を介抱している。"),
        target=NoticedOnWaking(TextWithUnassignedPeople("{actor}が介抱してくれたようだ。")),
    )
    by_kind = {
        **perceptions.by_kind,
        ActionKind.PICK_UP: replace(
            _seen("{actor}が{item}を拾った。"),
            on_failure=seen_clearly_only("{actor}が拾い損ねた。") if failure_witness else NoFailureWitness(),
        ),
        ActionKind.TRAVEL: _seen("{actor}が〈{passage}〉を抜けて「{destination}」へ去っていった。"),
        ActionKind.HAND_OVER: _seen("{actor}が{item}を{target}に渡した。", "{actor}があなたに{item}を渡した。"),
        ActionKind.TEND: tend,
    }
    lever = obj("lever", "well")
    pickaxe = replace(item_spec("pickaxe"), name=DisplayName("つるはし"))
    greet = replace(
        pull_lever(()),
        interaction_id=InteractionId("greet"),
        display_label=DisplayName("greet"),
        perceived_as=_seen("{actor}が{target}に会釈した。", "{actor}があなたに会釈した。"),
        reaches_unseen=True,
    )
    polish = replace(
        pull_lever(()),
        interaction_id=InteractionId("polish"),
        display_label=DisplayName("polish"),
        perceived_as=_seen("{actor}がつるはしを磨いた。"),
    )
    return compose_world(
        nouns(
            spots=(replace(spot("plaza"), name=DisplayName("広場")), spot("well")),
            passages=(passage("street", ("well", "plaza")),),
            objects=(lever,),
            item_specs=(
                pickaxe,
                replace(item_spec("rope"), name=DisplayName("ロープ")),
            ),
            sections=(_CAGE,),
        ),
        object_interactions=(
            ObjectInteractionDeclaration(
                obj=lever, interaction=replace(pull_lever(()), perceived_as=_seen("{actor}がレバーを引いた。"))
            ),
        ),
        section_accesses=(replace(access_to(_CAGE), perceived_as=_seen("{actor}が籠に乗った。")),),
        item_interactions=(ItemInteractionDeclaration(item_spec=pickaxe, interaction=polish),),
        person_interactions=(greet,),
        world_rules=replace(world_rules_for_tests(), tend=TendRule(revive_hp_rate=Rate(0.6))),
        built_in_action_perceptions_=replace(
            perceptions,
            by_kind=by_kind,
            ordinary_voice=_voice("{actor}が「{speech}」と言った。"),
            whisper=replace(
                _voice("{actor}が「{speech}」とささやいた。"), target=seen_clearly_only("{actor}が耳打ちした。")
            ),
        ),
    )


_SPECS = {_PICKAXE: ItemSpecId("pickaxe"), _ROPE: ItemSpecId("rope")}


def _acted(
    attempt: ActionAttempt,
    at_spot: SpotId | NotAtSpot = SpotId("well"),
    actor_as: Occupant = PersonBody(_HAL),
    present: PeopleWhoWereThere = PeopleWhoWereThere(),
) -> PersonActedEvent:
    return PersonActedEvent(
        **new_event_stamp(),
        world_id=_WORLD,
        attempt=attempt,
        at_spot=at_spot,
        actor_as=actor_as,
        item_specs=_SPECS,
        present=present,
        at=_NOW,
    )


def _sight(attempt: ActionAttempt) -> SightStimulus:
    stimulus = _translated(_acted(attempt), _acts_design())[0]
    assert isinstance(stimulus, SightStimulus)
    return stimulus


class TestStimulusTranslatorBuiltInActs:
    """StimulusTranslator が、組み込みの行為のイベントを、シナリオの BuiltInActionPerceptions の文の刺激に変えることを保証する。"""

    def test_picking_up_fills_the_item_name_and_keeps_the_manner(self) -> None:
        """ハルがつるはしをこっそり拾うと、井戸の見える刺激の文は「{actor}がつるはしを拾った。」で、こっそりのまま。"""
        stimulus = _sight(GroundItemPickupAttempt(_HAL, _PICKAXE, Stealthily()))

        assert (stimulus.where, stimulus.witness.clear.template.template, stimulus.manner, stimulus.kind) == (
            SpotId("well"),
            "{actor}がつるはしを拾った。",
            Stealthily(),
            StimulusKindInDeliveryOrder.ACT_OR_HAPPENING,
        )

    def test_travelling_fills_the_destination_name_at_the_spot_left(self) -> None:
        """ハルが井戸から広場へ向かうと、井戸の見える刺激の文は、古い run と同じく通ってゆく通路の名前つきの「{actor}が〈通り〉を抜けて「広場」へ去っていった。」になる。"""
        stimulus = _sight(TravelAttempt(_HAL, replace(spot("plaza"), name=DisplayName("広場"))))

        assert (stimulus.where, stimulus.witness.clear.template.template) == (
            SpotId("well"),
            "{actor}が〈street の通路〉を抜けて「広場」へ去っていった。",
        )

    def test_handing_over_two_items_joins_their_names_and_tells_the_recipient(self) -> None:
        """ハルがつるはしとロープをミナに渡すと、文の {item} は「つるはしとロープ」、ミナには相手の文が当たる。"""
        stimulus = _sight(ItemHandOverAttempt(_HAL, _MINA, (_PICKAXE, _ROPE), Openly()))

        assert isinstance(stimulus.target, SightTarget)
        assert (
            stimulus.witness.clear.template.template,
            stimulus.target.person,
            stimulus.target.texts.clear.template.template,
            stimulus.involved,
        ) == (
            "{actor}がつるはしとロープを{target}に渡した。",
            _MINA,
            "{actor}があなたにつるはしとロープを渡した。",
            (_HAL, _MINA),
        )

    def test_tending_tells_the_fallen_target_what_is_noticed_on_waking(self) -> None:
        """ハルが倒れたミナを介抱すると、ミナには起きてから気づく文「{actor}が介抱してくれたようだ。」が当たる。"""
        stimulus = _sight(TendAttempt(_HAL, _MINA))

        assert isinstance(stimulus.target, SightTarget)
        assert stimulus.target.texts.noticed_later == TextWithUnassignedPeople("{actor}が介抱してくれたようだ。").about(
            {"actor": _HAL}
        )

    def test_speaking_aloud_makes_a_voice_with_the_words(self) -> None:
        """ハルが「やあ」と話すと、見える刺激に続いて、文が「{actor}が「やあ」と言った。」の、誰宛てでもない声ができ、声は言葉に入ったハル自身の名前を見る。"""
        design = _acts_design()
        _, voice = _translated(_acted(SpeechAttempt(_HAL, OrdinaryVoice(), SpeechContent("やあ"))), design)

        assert isinstance(voice, SoundStimulus)
        assert (voice.clear.template.template, voice.source) == (
            "{actor}が「やあ」と言った。",
            Voice(NotWhispered(), (NameInWords(_HAL, "やあ", design.name_learning_texts.learned),)),
        )

    def test_act_stimuli_carry_where_people_were_before_the_effect(self) -> None:
        """効果の前にミナが井戸にいたと PersonActedEvent が持つとき、ハルが話した見える刺激にも声にも、その居場所が載る (D2216)。"""
        before = PeopleWhoWereThere({_MINA: AtSpot(SpotId("well"), OpenArea())})

        stimuli = _translated(
            _acted(SpeechAttempt(_HAL, OrdinaryVoice(), SpeechContent("やあ")), present=before), _acts_design()
        )

        assert [type(stimulus) for stimulus in stimuli] == [SightStimulus, SoundStimulus]
        assert all(isinstance(s, (SightStimulus, SoundStimulus)) and s.present == before for s in stimuli)

    def test_whispering_makes_a_voice_whispered_to_the_listener(self) -> None:
        """ハルがミナにささやくと、声はミナ宛てで言葉に入ったハル自身の名前を見て、見える刺激ではミナに相手の文が当たる。"""
        design = _acts_design()
        sight, voice = _translated(_acted(SpeechAttempt(_HAL, Whisper(_MINA), SpeechContent("静かに"))), design)

        assert isinstance(sight, SightStimulus) and isinstance(sight.target, SightTarget)
        assert isinstance(voice, SoundStimulus)
        assert (sight.target.person, voice.source, voice.involved) == (
            _MINA,
            Voice(_MINA, (NameInWords(_HAL, "静かに", design.name_learning_texts.learned),)),
            (_HAL, _MINA),
        )

    def test_entering_a_section_uses_its_declared_perception(self) -> None:
        """ハルが籠に乗ると、区画の出入りの宣言の文「{actor}が籠に乗った。」の刺激になる。"""
        stimulus = _sight(EnterSectionAttempt(_HAL, access_to(_CAGE)))

        assert stimulus.witness.clear.template.template == "{actor}が籠に乗った。"

    def test_leaving_a_section_uses_its_declared_perception(self) -> None:
        """ハルが籠から降りるときも、区画の出入りの宣言の文「{actor}が籠に乗った。」の刺激になる。"""
        stimulus = _sight(LeaveSectionAttempt(_HAL, access_to(_CAGE)))

        assert stimulus.witness.clear.template.template == "{actor}が籠に乗った。"

    def test_item_whose_kind_was_not_read_is_refused(self) -> None:
        """行為の時点で種類を読めなかった品物を拾ったイベントは、呼び名を埋められないので PerceivedItemSpecNotGivenException を投げる。"""
        event = replace(_acted(GroundItemPickupAttempt(_HAL, _PICKAXE, Openly())), item_specs={})

        with pytest.raises(PerceivedItemSpecNotGivenException):
            _translated(event, _acts_design())

    def test_acting_while_at_no_spot_makes_no_stimulus(self) -> None:
        """どの場所にもいない (移動中の) 人の行為は、見える刺激も聞こえる刺激も作らない。"""
        event = _acted(WaitAttempt(_HAL, NoReason()), at_spot=NotAtSpot())

        assert _translated(event, _acts_design()) == ()

    def test_departed_actor_is_marked_on_the_stimulus(self) -> None:
        """去った人として動くハルが拾うと、見える刺激は行った人が去った人だと持つ。"""
        event = _acted(GroundItemPickupAttempt(_HAL, _PICKAXE, Openly()), actor_as=DepartedPerson(_HAL))

        [stimulus] = _translated(event, _acts_design())

        assert isinstance(stimulus, SightStimulus) and stimulus.actor_departed is True


class TestStimulusTranslatorDeclaredInteractions:
    """StimulusTranslator が、作者が宣言した操作のイベントを、その操作の perceived_as の文の刺激に変えることを保証する。"""

    def test_object_interaction_uses_the_declared_perception(self) -> None:
        """ハルが井戸のレバーを引くと、操作の宣言の文「{actor}がレバーを引いた。」の刺激になる。"""
        design = _acts_design()
        lever = design.nouns.object_of(ObjectId("lever"))
        interaction = design.interaction_on_object(ObjectId("lever"), InteractionId("pull_lever"))

        stimulus = _sight(ObjectInteractionAttempt(_HAL, lever, interaction, ChosenArguments(), Openly()))

        assert stimulus.witness.clear.template.template == "{actor}がレバーを引いた。"

    def test_carried_item_interaction_uses_the_perception_declared_on_its_kind(self) -> None:
        """ハルが持っているつるはしを磨くと、品物の種類 (つるはし) の操作の文「{actor}がつるはしを磨いた。」の刺激になる。"""
        design = _acts_design()
        polish = design.interaction_on_item(ItemSpecId("pickaxe"), InteractionId("polish"))

        stimulus = _sight(CarriedItemInteractionAttempt(_HAL, _PICKAXE, polish, ChosenArguments(), Openly()))

        assert stimulus.witness.clear.template.template == "{actor}がつるはしを磨いた。"

    def test_person_interaction_tells_its_target(self) -> None:
        """ハルがミナに会釈すると、ミナには相手の文「{actor}があなたに会釈した。」が当たる。"""
        greet = _acts_design().person_interaction(InteractionId("greet"))

        stimulus = _sight(PersonInteractionAttempt(_HAL, _MINA, greet, ChosenArguments(), Openly()))

        assert isinstance(stimulus.target, SightTarget)
        assert (stimulus.target.person, stimulus.target.texts.clear.template.template) == (
            _MINA,
            "{actor}があなたに会釈した。",
        )

    def test_person_interaction_at_someone_in_the_dark_with_a_target_text_is_refused(self) -> None:
        """暗がりの誰かに会釈すると、相手がイベントに残らず相手の文を当てられないので PerceptionTargetNotGivenException を投げる。"""
        design = _acts_design()
        greet = design.person_interaction(InteractionId("greet"))

        with pytest.raises(PerceptionTargetNotGivenException):
            _translated(
                _acted(PersonInteractionAttempt(_HAL, SomeoneInTheDark(), greet, ChosenArguments(), Openly())), design
            )

    def test_carried_item_whose_kind_was_not_read_is_refused(self) -> None:
        """種類を読めなかった品物への操作は、どの種類の宣言かを引けないので PerceivedItemSpecNotGivenException を投げる。"""
        design = _acts_design()
        polish = design.interaction_on_item(ItemSpecId("pickaxe"), InteractionId("polish"))
        event = replace(
            _acted(CarriedItemInteractionAttempt(_HAL, _PICKAXE, polish, ChosenArguments(), Openly())), item_specs={}
        )

        with pytest.raises(PerceivedItemSpecNotGivenException):
            _translated(event, design)


_REFUSED = TextWithUnassignedPeople("手がふさがっていて拾えない。").about({})


def _failed(
    reason: CommonRuleRefusal | PreconditionRefusal | WorldStateRefusal, at_spot: SpotId | NotAtSpot = SpotId("well")
) -> ActionAttemptFailedEvent:
    attempt = GroundItemPickupAttempt(_HAL, _PICKAXE, Openly())
    return ActionAttemptFailedEvent(
        **new_event_stamp(),
        world_id=_WORLD,
        refusal=ActionRefusal(attempt=attempt, reason=reason, text=_REFUSED),
        at_spot=at_spot,
        actor_as=PersonBody(_HAL),
        item_specs=_SPECS,
        at=_NOW,
    )


_WORLD_REFUSED = WorldStateRefusal(RefusalCode("PERSON_INVENTORY.HANDS_FULL"))


class TestStimulusTranslatorFailedActs:
    """StimulusTranslator が、断られた行為を、本人には何も届けず (理由は行動の結果で返す)、見ていた人には作者が書いたときだけ失敗の文の刺激にすることを保証する。"""

    def test_refusal_by_a_common_rule_makes_no_stimulus(self) -> None:
        """行っている最中 (Busy) で断られた拾う行為は、失敗の文を宣言していても、刺激を作らない。周りから見て何も起きていないため。"""
        stimuli = _translated(_failed(Busy()), _acts_design(failure_witness=True))

        assert stimuli == ()

    def test_refusal_while_changing_the_world_is_seen_when_the_author_wrote_it(self) -> None:
        """世界を変える途中で断られ、作者が失敗の文を書いていれば、「{actor}が拾い損ねた。」の見える刺激だけができ、本人には届けない印が付く。"""
        [seen] = _translated(_failed(_WORLD_REFUSED), _acts_design(failure_witness=True))

        assert isinstance(seen, SightStimulus)
        assert (seen.where, seen.witness.clear.template.template, seen.target, seen.withheld_from, seen.kind) == (
            SpotId("well"),
            "{actor}が拾い損ねた。",
            NoTarget(),
            frozenset({_HAL}),
            StimulusKindInDeliveryOrder.ACT_OR_HAPPENING,
        )

    def test_refusal_by_the_precondition_is_seen_when_the_author_wrote_it(self) -> None:
        """行為ごとの前提で断られ、作者が失敗の文を書いていれば、見える刺激だけができる。"""
        reason = PreconditionRefusal(HiddenFailure(ConditionPath.root()))

        stimuli = _translated(_failed(reason), _acts_design(failure_witness=True))

        assert [type(stimulus) for stimulus in stimuli] == [SightStimulus]

    def test_refusal_without_a_failure_text_makes_no_stimulus(self) -> None:
        """作者が失敗の文を書いていなければ、世界を変える途中で断られても、刺激を作らない。"""
        stimuli = _translated(_failed(_WORLD_REFUSED), _acts_design())

        assert stimuli == ()

    def test_refusal_at_no_spot_makes_no_stimulus(self) -> None:
        """どの場所にもいない人が断られたときは、失敗の文があっても、刺激を作らない。"""
        event = _failed(_WORLD_REFUSED, at_spot=NotAtSpot())

        stimuli = _translated(event, _acts_design(failure_witness=True))

        assert stimuli == ()


def _happening(name: str, notice: HappeningNotice | NoNotice) -> HappeningDeclaration:
    return HappeningDeclaration(
        happening_id=HappeningId(name), condition=AlwaysHolds(), effect=ChangesNothing(), once=True, notice=notice
    )


_RUMBLE = SoundDeclaration(
    loudness=Loudness.LOUD,
    clear=TextWithUnassignedPeople("坑道の奥で岩が崩れた。"),
    muffled=TextWithUnassignedPeople("どこかで低い音がした。"),
)


def _happenings_design() -> WorldDesign:
    well = spot("well")
    return compose_world(
        nouns(spots=(well,)),
        happenings=(
            _happening(
                "lamp_flicker", SightAt(spot=well, texts=seen_clearly_only("井戸の灯が揺れた。"), salience=Background())
            ),
            _happening("cave_in", SoundFrom(spot=well, sound=_RUMBLE, salience=Notable())),
            _happening(
                "bell",
                AnnouncementTo(
                    audience=PeopleSelection(where=AlwaysHolds()),
                    text=TextWithUnassignedPeople("招集の鐘が鳴った。"),
                    salience=Notable(),
                ),
            ),
            _happening("quiet", NoNotice()),
        ),
    )


_HAL_AT_THE_WELL = PeopleWhoWereThere({_HAL: AtSpot(SpotId("well"), OpenArea())})
_HAL_IN_THE_SHAFT = PeopleWhoWereThere({_HAL: AtSpot(SpotId("shaft"), OpenArea())})


def _fired(
    name: str, refusal: RefusalCode | NoRefusal = NoRefusal(), present: PeopleWhoWereThere = PeopleWhoWereThere()
) -> HappeningFiredEvent:
    return HappeningFiredEvent(
        **new_event_stamp(),
        world_id=_WORLD,
        happening_id=HappeningId(name),
        at=_NOW,
        audience=frozenset({_HAL}) if name == "bell" else frozenset(),
        present=present,
        refusal=refusal,
    )


class TestStimulusTranslatorHappenings:
    """StimulusTranslator が、出来事の発火を、その出来事の宣言の知らせ (notice) の刺激に変えることを保証する。"""

    def test_sight_notice_is_seen_at_its_spot_even_without_audience(self) -> None:
        """SightAt の知らせは、知らせの相手がいなくても、井戸の見える刺激「井戸の灯が揺れた。」になる。"""
        [stimulus] = _translated(_fired("lamp_flicker"), _happenings_design())

        assert isinstance(stimulus, SightStimulus)
        assert (stimulus.where, stimulus.witness.clear.template.template, stimulus.involved, stimulus.salience) == (
            SpotId("well"),
            "井戸の灯が揺れた。",
            (),
            Background(),
        )

    def test_sight_notice_carries_where_people_were_before_the_effect(self) -> None:
        """発火のイベントに、効果の前にハルが井戸にいたことが載っていれば、井戸の見える刺激はその居場所を持つ (D2207)。"""
        event = _fired("lamp_flicker", present=_HAL_AT_THE_WELL)

        [stimulus] = _translated(event, _happenings_design())

        assert isinstance(stimulus, SightStimulus)
        assert stimulus.present == _HAL_AT_THE_WELL

    def test_sound_notice_is_a_noise_from_its_spot(self) -> None:
        """SoundFrom の知らせは、井戸で鳴った大きい物音「坑道の奥で岩が崩れた。」になる。"""
        [stimulus] = _translated(_fired("cave_in"), _happenings_design())

        assert isinstance(stimulus, SoundStimulus)
        assert (
            stimulus.origin,
            stimulus.loudness,
            stimulus.clear.template.template,
            stimulus.source,
            stimulus.kind,
        ) == (
            SpotId("well"),
            Loudness.LOUD,
            "坑道の奥で岩が崩れた。",
            Noise(),
            StimulusKindInDeliveryOrder.ACT_OR_HAPPENING,
        )

    def test_announcement_goes_to_the_audience_chosen_before_the_effect(self) -> None:
        """AnnouncementTo の知らせは、イベントに載った相手 (ハル) への世界の知らせになる。"""
        [stimulus] = _translated(_fired("bell"), _happenings_design())

        assert stimulus == AnnouncementStimulus(
            audience=frozenset({_HAL}),
            text=TextWithUnassignedPeople("招集の鐘が鳴った。").about({}),
            salience=Notable(),
            kind=StimulusKindInDeliveryOrder.ACT_OR_HAPPENING,
            at=_NOW,
        )

    def test_refused_firing_makes_no_stimulus(self) -> None:
        """効果を当てる途中で断られた発火は、知らせを宣言していても刺激を作らない。"""
        event = _fired("cave_in", RefusalCode("WORLD_FLAGS.ALREADY_RAISED"))

        assert _translated(event, _happenings_design()) == ()

    def test_happening_without_notice_makes_no_stimulus(self) -> None:
        """知らせを宣言していない出来事の発火は、刺激を作らない。"""
        assert _translated(_fired("quiet"), _happenings_design()) == ()

    def test_firing_of_an_undeclared_happening_is_refused(self) -> None:
        """宣言に無い出来事の発火を渡すと、どの知らせかを引けないので UndeclaredVerbException を投げる。"""
        with pytest.raises(UndeclaredVerbException):
            _translated(_fired("unknown"), _happenings_design())


_LEVERS = levers_at("shaft")
_BOTH_LEVERS = both_levers(
    _LEVERS,
    complete_notice=AnnouncementTo(
        audience=PeopleSelection(where=AlwaysHolds()),
        text=TextWithUnassignedPeople("岩が動いた。"),
        salience=Notable(),
    ),
    timeout_notice=SoundFrom(spot=spot("shaft"), sound=_RUMBLE, salience=Notable()),
)


def _joint_actions_design() -> WorldDesign:
    return compose_world(
        nouns(spots=(spot("shaft"),), objects=_LEVERS),
        object_interactions=pushing(_LEVERS),
        joint_actions=(_BOTH_LEVERS,),
    )


def _completed(refusal: RefusalCode | NoRefusal = NoRefusal()) -> JointActionCompletedEvent:
    return JointActionCompletedEvent(
        **new_event_stamp(),
        world_id=_WORLD,
        joint_id=_BOTH_LEVERS.joint_id,
        at=_NOW,
        parts_done=frozenset(),
        audience=frozenset({_HAL}),
        present=PeopleWhoWereThere(),
        refusal=refusal,
    )


def _timed_out(
    refusal: RefusalCode | NoRefusal = NoRefusal(), present: PeopleWhoWereThere = PeopleWhoWereThere()
) -> JointActionTimedOutEvent:
    return JointActionTimedOutEvent(
        **new_event_stamp(),
        world_id=_WORLD,
        joint_id=_BOTH_LEVERS.joint_id,
        at=_NOW,
        parts_done=frozenset(),
        audience=frozenset(),
        present=present,
        refusal=refusal,
    )


class TestStimulusTranslatorJointActions:
    """StimulusTranslator が、二人で合わせる操作の揃い・時間切れを、宣言の complete_notice / timeout_notice の刺激に変えることを保証する。"""

    def test_completion_becomes_the_complete_notice_to_its_audience(self) -> None:
        """両方の梃子が揃うと、complete_notice の「岩が動いた。」が、イベントに載った相手 (ハル) への世界の知らせになる。"""
        [stimulus] = _translated(_completed(), _joint_actions_design())

        assert stimulus == AnnouncementStimulus(
            audience=frozenset({_HAL}),
            text=TextWithUnassignedPeople("岩が動いた。").about({}),
            salience=Notable(),
            kind=StimulusKindInDeliveryOrder.ACT_OR_HAPPENING,
            at=_NOW,
        )

    def test_timeout_becomes_the_timeout_notice(self) -> None:
        """窓を過ぎると、timeout_notice の坑道で鳴る物音「坑道の奥で岩が崩れた。」になる。"""
        [stimulus] = _translated(_timed_out(), _joint_actions_design())

        assert isinstance(stimulus, SoundStimulus)
        assert (stimulus.origin, stimulus.clear.template.template) == (SpotId("shaft"), "坑道の奥で岩が崩れた。")

    def test_timeout_sound_carries_where_people_were_before_the_effect(self) -> None:
        """時間切れのイベントに、効果の前にハルが坑道にいたことが載っていれば、坑道の物音はその居場所を持つ (D2207)。"""
        [stimulus] = _translated(_timed_out(present=_HAL_IN_THE_SHAFT), _joint_actions_design())

        assert isinstance(stimulus, SoundStimulus)
        assert stimulus.present == _HAL_IN_THE_SHAFT

    def test_refused_completion_makes_no_stimulus(self) -> None:
        """効果を当てる途中で断られた揃いは、知らせを宣言していても刺激を作らない。"""
        event = _completed(RefusalCode("GAME_WORLD.INVENTORY_FULL"))

        assert _translated(event, _joint_actions_design()) == ()

    def test_refused_timeout_makes_no_stimulus(self) -> None:
        """効果を当てる途中で断られた時間切れは、知らせを宣言していても刺激を作らない。"""
        event = _timed_out(RefusalCode("GAME_WORLD.INVENTORY_FULL"))

        assert _translated(event, _joint_actions_design()) == ()


_RESCUED = OutcomeDeclaration(
    outcome_id=OutcomeId("rescued"),
    announcement=TextWithUnassignedPeople("{each_person}は昇降機で外へ出た。"),
)


def _outcome_decided(outcome: Outcome) -> PersonOutcomeDecidedEvent:
    return PersonOutcomeDecidedEvent(**new_event_stamp(), world=_WORLD, person=_HAL, outcome=outcome, at=_NOW)


class TestStimulusTranslatorOutcomes:
    """StimulusTranslator が、結末が決まったことを、本人だけに宛てた結末の知らせに変えることを保証する。"""

    def test_declared_outcome_becomes_a_notable_announcement_to_the_person_alone(self) -> None:
        """ハルの結末が「救出」に決まると、ハルだけに宛てた目立つ世界の知らせ「ハルは昇降機で外へ出た。」になり、世界から外れたハルにも届く。"""
        [stimulus] = _translated(_outcome_decided(DeclaredOutcome(_RESCUED)), _design())

        assert stimulus == AnnouncementStimulus(
            audience=frozenset({_HAL}),
            text=TextWithUnassignedPeople("{each_person}は昇降機で外へ出た。").about({"each_person": _HAL}),
            salience=Notable(),
            kind=StimulusKindInDeliveryOrder.OUTCOME_DECIDED,
            at=_NOW,
            reaches_who_left_the_world=True,
        )

    def test_death_makes_no_announcement(self) -> None:
        """ハルの結末が死んだこと (Died) に決まっても、作者の文が無いので刺激を作らない。"""
        assert _translated(_outcome_decided(Died()), _design()) == ()


_DAWN = TextWithUnassignedPeople("空が白み、朝になった。")


def _time_of_day_design() -> WorldDesign:
    return compose_world(
        nouns(),
        day_night=DayNightDeclaration(
            ticks_per_day=Ticks(48),
            starts_at=TimeOfDay(0),
            phases=(
                DayPhaseDeclaration(
                    name=DayPhaseName("predawn"),
                    display_name=DisplayName("predawn"),
                    begins_at=TimeOfDay(0),
                    dark=True,
                    announcement=NoAnnouncement(),
                    audience=EveryoneAwake(),
                ),
                DayPhaseDeclaration(
                    name=DayPhaseName("morning"),
                    display_name=DisplayName("morning"),
                    begins_at=TimeOfDay(12),
                    dark=False,
                    announcement=_DAWN,
                    audience=EveryoneAwake(),
                ),
            ),
        ),
    )


def _phase_entered(phase: str, before: str) -> TimeOfDayChangedEvent:
    return TimeOfDayChangedEvent(
        **new_event_stamp(),
        world_id=_WORLD,
        before=DayPhaseName(before),
        after=DayPhaseName(phase),
        at=_NOW,
    )


class TestStimulusTranslatorTimeOfDay:
    """StimulusTranslator が、時間帯に入ったことを、翻訳する時点の世界で起きている相手への目立たない世界の知らせに変えることを保証する。"""

    def test_entering_morning_becomes_a_background_announcement_to_those_awake(self) -> None:
        """朝に入ると、起きているハルへの目立たない世界の知らせ「空が白み、朝になった。」になり、気を失っているアキには宛てない。"""
        world = _hal_awake_and_aki_fainted()

        [stimulus] = _translated(_phase_entered("morning", "predawn"), _time_of_day_design(), world.facts())

        assert stimulus == AnnouncementStimulus(
            audience=frozenset({_HAL}),
            text=_DAWN.about({}),
            salience=Background(),
            kind=StimulusKindInDeliveryOrder.TIME_OF_DAY_CHANGED,
            at=_NOW,
            kept_while_fainted=False,
        )

    def test_entering_a_phase_without_announcement_makes_no_stimulus(self) -> None:
        """知らせの文を書いていない夜明け前に入っても、刺激を作らない。"""
        world = _hal_awake_and_aki_fainted()

        assert _translated(_phase_entered("predawn", "morning"), _time_of_day_design(), world.facts()) == ()


_AKI = PersonId("aki")


def _hal_awake_and_aki_fainted() -> WorldSession:
    well = spot("well")
    world = world_in_memory(
        world=_WORLD,
        people=(_HAL, _AKI),
        spots=(well,),
        vitals=tuple(PersonVitals.start(person, HitPoints(current=10, maximum=10)) for person in (_HAL, _AKI)),
    )
    for person in (_HAL, _AKI):
        world.aggregates().whereabouts().place(PersonBody(person), well)
    world.aggregates().vitals(_AKI).take_damage(Damage(10), _NOW, WorldHappening())
    return world
