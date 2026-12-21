from __future__ import annotations

from dataclasses import replace

from ai_rpg_world.game_world.domain.perception import (
    AnnouncementStimulus,
    Background,
    BodilyStimulus,
    Notable,
    NoTarget,
    NotNoticedLater,
    NotSeenWithoutActor,
    Salience,
    SightStimulus,
    SightTexts,
    SoundStimulus,
    Stimulus,
    Voice,
)
from ai_rpg_world.game_world.domain.perception.sound_stimulus import NotWhispered
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.sound import Loudness
from ai_rpg_world.game_world.domain.value_object import WorldTick
from tests.game_world.domain.perception._builders import ALICE, SQUARE, about

_AT = WorldTick(2)


def _bodily(salience: Salience = Notable()) -> BodilyStimulus:
    return BodilyStimulus(
        person=ALICE,
        text=about("足が痛む"),
        salience=salience,
        kind=StimulusKindInDeliveryOrder.ACT_OR_HAPPENING,
        at=_AT,
    )


def _sight(
    salience: Salience = Notable(), *, kind: StimulusKindInDeliveryOrder = StimulusKindInDeliveryOrder.ACT_OR_HAPPENING
) -> SightStimulus:
    texts = SightTexts(
        clear=about("扉が開いた"),
        dim=about("何かが動いた"),
        unseen_actor=NotSeenWithoutActor(),
        noticed_later=NotNoticedLater(),
    )
    return SightStimulus(
        where=SQUARE,
        witness=texts,
        target=NoTarget(),
        seen_in_dark=False,
        actor_departed=False,
        involved=(ALICE,),
        salience=salience,
        kind=kind,
        at=_AT,
    )


def _sound(salience: Salience = Notable()) -> SoundStimulus:
    return SoundStimulus(
        origin=SQUARE,
        loudness=Loudness.LOUD,
        clear=about("扉の軋む音がした"),
        muffled=about("何かの音がした"),
        noticed_later=NotNoticedLater(),
        source=Voice(whispered_to=NotWhispered()),
        involved=(ALICE,),
        salience=salience,
        kind=StimulusKindInDeliveryOrder.ACT_OR_HAPPENING,
        at=_AT,
    )


def _announcement(salience: Salience = Notable()) -> AnnouncementStimulus:
    return AnnouncementStimulus(
        audience=frozenset({ALICE}),
        text=about("夜が明けた"),
        salience=salience,
        kind=StimulusKindInDeliveryOrder.ACT_OR_HAPPENING,
        at=_AT,
    )


def _in_delivery_order(*stimuli: Stimulus) -> list[Stimulus]:
    return sorted(stimuli, key=lambda stimulus: stimulus.delivery_rank())


class TestDeliveryRank:
    """刺激の delivery_rank が、本人の体 → 見える → 聞こえる → 世界の知らせ、同じ感覚なら目立つものを先にする順を、種類が同じ刺激の間で決めることを保証する。"""

    def test_senses_are_ordered_body_sight_sound_announcement(self) -> None:
        """知らせ・音・見える・体の順に並べても、体 → 見える → 聞こえる → 知らせの順になる。"""
        stimuli = (_announcement(), _sound(), _sight(), _bodily())

        assert _in_delivery_order(*stimuli) == [stimuli[3], stimuli[2], stimuli[1], stimuli[0]]

    def test_notable_comes_before_background_of_the_same_sense(self) -> None:
        """同じ見える刺激なら、目立つ刺激が目立たない刺激より先になる。"""
        quiet, loud = _sight(Background()), _sight(Notable())

        assert _in_delivery_order(quiet, loud) == [loud, quiet]

    def test_sense_outranks_salience(self) -> None:
        """目立たない本人の体の刺激でも、目立つ見える刺激より先になる。"""
        quiet_body, loud_sight = _bodily(Background()), _sight(Notable())

        assert _in_delivery_order(loud_sight, quiet_body) == [quiet_body, loud_sight]


_TOLD_IN_THIS_ORDER = (
    StimulusKindInDeliveryOrder.ACT_OR_HAPPENING,
    StimulusKindInDeliveryOrder.PERSON_TELEPORTED_IN,
    StimulusKindInDeliveryOrder.PERSON_WALKED_IN,
    StimulusKindInDeliveryOrder.MONSTER_FLED,
    StimulusKindInDeliveryOrder.MONSTER_DIED,
    StimulusKindInDeliveryOrder.PERSON_FELL,
    StimulusKindInDeliveryOrder.PERSON_DIED_AFTER_FALLING,
    StimulusKindInDeliveryOrder.PERSON_DIED_ON_THE_SPOT,
    StimulusKindInDeliveryOrder.ITEM_RECEIVED,
    StimulusKindInDeliveryOrder.STATUS_EFFECT_ENDED,
    StimulusKindInDeliveryOrder.STATUS_EFFECT_BEGAN,
    StimulusKindInDeliveryOrder.BALLOT_CAST,
    StimulusKindInDeliveryOrder.BALLOT_RETURNED,
    StimulusKindInDeliveryOrder.GROUP_DECISION_ENDED,
    StimulusKindInDeliveryOrder.OUTCOME_DECIDED,
)


class TestKindsAreToldInTheDecidedOrder:
    """1 つのまとまりに並びうる種類を、D2553 の表の順 (作者の文 → 着いた → 獣 → 人 → 各種の知らせ) に届けることを保証する。"""

    def test_kinds_follow_the_table(self) -> None:
        """表の種類の見える刺激を逆の順に渡しても、表の順に並ぶ。"""
        stimuli = [_sight(kind=kind) for kind in reversed(_TOLD_IN_THIS_ORDER)]

        assert [stimulus.kind for stimulus in _in_delivery_order(*stimuli)] == list(_TOLD_IN_THIS_ORDER)

    def test_kind_outranks_sense_and_salience(self) -> None:
        """作者の目立たない知らせでも、倒れた人の目立つ見える刺激より先になる。"""
        told, fell = _announcement(Background()), _sight(kind=StimulusKindInDeliveryOrder.PERSON_FELL)

        assert _in_delivery_order(fell, told) == [told, fell]


_DELIVERED_ON_TOP_OF_OTHERS = {
    StimulusKindInDeliveryOrder.PERSON_TELEPORTED_IN,
    StimulusKindInDeliveryOrder.MONSTER_FLED,
    StimulusKindInDeliveryOrder.MONSTER_DIED,
    StimulusKindInDeliveryOrder.PERSON_FELL,
    StimulusKindInDeliveryOrder.PERSON_DIED_ON_THE_SPOT,
    StimulusKindInDeliveryOrder.OWN_DEATH,
    StimulusKindInDeliveryOrder.STATUS_EFFECT_ENDED,
    StimulusKindInDeliveryOrder.STATUS_EFFECT_BEGAN,
}


class TestPerceivedEvenWithOthers:
    """ほかの刺激と重なっても届けるかが、刺激の種類で決まることを保証する。"""

    def test_only_these_kinds_of_sights_are_delivered_on_top_of_others(self) -> None:
        """見える刺激のうち重ねて届けるのは、転移で着いた・獣が逃げた・獣が死んだ・人が倒れた・人がその場で死んだ・自分が死んだ・状態にかかった・状態が終わった、の 8 種類だけ。"""
        kinds = {kind for kind in StimulusKindInDeliveryOrder if _sight(kind=kind).always_delivered}

        assert kinds == _DELIVERED_ON_TOP_OF_OTHERS

    def test_bodily_stimuli_follow_the_same_kinds(self) -> None:
        """本人の体の刺激も同じ 8 種類だけを重ねて届ける。"""
        kinds = {kind for kind in StimulusKindInDeliveryOrder if replace(_bodily(), kind=kind).always_delivered}

        assert kinds == _DELIVERED_ON_TOP_OF_OTHERS

    def test_sounds_and_announcements_are_not(self) -> None:
        """音と知らせの刺激は、人が倒れた種類でも重ねて届ける印を持たない。"""
        fell = StimulusKindInDeliveryOrder.PERSON_FELL

        assert not replace(_sound(), kind=fell).always_delivered
        assert not replace(_announcement(), kind=fell).always_delivered
