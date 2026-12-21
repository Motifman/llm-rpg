"""倒れた人が猶予を使い切って死んだとき (PersonDiedEvent)、体のある場所の人に、目撃の規則どおりに死んだ文が届き、死んだ本人には本人向けの文だけが届くことを、確定したイベントを届ける配線の上で保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.being.contract.text_with_people import PersonInText
from ai_rpg_world.game_world.application.world_perception_senses import WorldPerceptionSenses
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception import BodilyStimulus
from ai_rpg_world.game_world.domain.perception.not_perceived_reason import NotPerceivedReason
from ai_rpg_world.game_world.domain.perception.perceiver_in_world import perceiver_in_world
from ai_rpg_world.game_world.domain.perception.perception_delivery_report import StimulusDeliveryResult
from ai_rpg_world.game_world.domain.perception.perception_outcome import NotPerceived
from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
from ai_rpg_world.game_world.domain.person.world_catches_up_with_deaths import WorldCatchesUpWithDeaths
from ai_rpg_world.game_world.domain.value_object import WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from tests.game_world.support.people_falling_world import (
    AKI,
    FUYU,
    GEN,
    HARU,
    KAI,
    MIO,
    NATSU,
    SAYO,
    WorldOfEightPeople,
)

_DIED = "倒れていた{actor}が、息を引き取った。"
_DIED_IN_THE_DARK = "暗がりで、倒れていた人影が息をしなくなった。"


class _World(WorldOfEightPeople):
    def report_of_the_death(self) -> StimulusDeliveryResult:
        return self.report_of(_DIED, _DIED_IN_THE_DARK)


class TestSeenInTheSamePlace:
    """死んだ文が、体のある場所で見ていた人にだけ届くことを保証する。"""

    def test_haru_beside_sayo_sees_her_die(self) -> None:
        """広場で倒れたサヨが 2 巡りの猶予を使い切ると、同じ広場のハルに「倒れていた{actor}が、息を引き取った。」が届き、{actor} にはサヨの見た目が入る。"""
        world = _World()
        world.faints(SAYO)

        world.passes_ticks(2)

        (died,) = [body for body in world.observations.bodies_of(HARU) if body.template == _DIED]
        assert died.people["actor"] == PersonInText(handle=1, appearance="sayo の見た目", visible_name=None)

    def test_death_is_not_told_before_the_grace_runs_out(self) -> None:
        """猶予が 2 巡りなら、1 巡りたっただけではサヨは倒れたままで、ハルに死んだ文は届かない。"""
        world = _World()
        world.faints(SAYO)

        world.passes_ticks(1)

        assert _DIED not in world.observations.templates_of(HARU)

    def test_the_dead_herself_does_not_see_it_from_outside(self) -> None:
        """死んだサヨ本人には、外から見た死んだ文は届かない。去った人が動かない世界では、死んだ人はもともと受け取る人に入らない (本人に渡さない決まりは TestSeenByTheDeparted が見張る)。"""
        world = _World()
        world.faints(SAYO)

        world.passes_ticks(2)

        assert _DIED not in world.observations.templates_of(SAYO)

    def test_gen_in_another_place_is_not_told(self) -> None:
        """隣の広間のゲンには届かず、記録に理由「その場にいない」が残らない (届く見込みが無いので並ばない)。"""
        world = _World()
        world.faints(SAYO)

        world.passes_ticks(2)

        died = world.report_of_the_death()
        assert _DIED not in world.observations.templates_of(GEN)
        assert GEN not in {*died.perceived_by, *died.kept_for, *died.missed_by}

    def test_natsu_fainted_beside_her_neither_sees_nor_keeps_it(self) -> None:
        """同じ広場で気を失っているナツには届かず、起きてから知る文も無いので、ためもしない (記録に「気を失っている」)。"""
        world = _World()
        world.faints(SAYO)
        world.passes_ticks(1)
        world.faints(NATSU)

        world.passes_ticks(1)

        died = world.report_of_the_death()
        assert NATSU not in {*died.perceived_by, *died.kept_for}
        assert died.missed_by[NATSU] is NotPerceivedReason.UNCONSCIOUS


class TestSeenAsTheLightAllows:
    """死んだ文が、場所の明るさに応じて、名前・人影・見えない、に分かれることを保証する。"""

    def test_in_the_dark_fuyu_sees_only_a_shape(self) -> None:
        """暗い穴蔵でアキが死ぬと、フユには誰か分からない「暗がりで、倒れていた人影が息をしなくなった。」が届く。"""
        world = _World()
        world.faints(AKI)

        world.passes_ticks(2)

        assert _DIED_IN_THE_DARK in world.observations.templates_of(FUYU)
        assert _DIED not in world.observations.templates_of(FUYU)

    def test_in_pitch_dark_kai_beside_her_does_not_see_it(self) -> None:
        """真っ暗な縦穴でミオが死んでも、同じ縦穴のカイには届かず、記録に理由「暗すぎる」が残る。"""
        world = _World()
        world.faints(MIO)

        world.passes_ticks(2)

        assert world.observations.templates_of(KAI) == []
        assert world.report_of_the_death().missed_by[KAI] is NotPerceivedReason.TOO_DARK


class TestSeenByTheDeparted:
    """死んだ人が去った人として残る世界 (departed_persons_act) で、先に死んだ人には見え、死んだ本人には外から見た文が届かないことを保証する。"""

    def test_haru_already_departed_sees_sayo_die(self) -> None:
        """広場で先に死んで去った人になったハルには、サヨが死んだ文が名前で届く。"""
        world = _World(departed_persons_act=True)
        world.dies_at_once(HARU)
        world.faints(SAYO)

        world.passes_ticks(2)

        assert _DIED in world.observations.templates_of(HARU)

    def test_sayo_departing_does_not_see_her_own_death(self) -> None:
        """死んで去った人として同じ広場に置かれるサヨ本人には、外から見た死んだ文は届かない。"""
        world = _World(departed_persons_act=True)
        world.faints(SAYO)

        world.passes_ticks(2)

        assert _DIED not in world.observations.templates_of(SAYO)
        assert SAYO not in world.report_of_the_death().perceived_by


_OWN_DEATH = "あなたは倒れて動けないまま、息を引き取った。"
_OWN_DEATH_AT_ONCE = "あなたはその場で息絶えた。"


def _mio_is_killed(session: WorldSession) -> None:
    facts, vitals = session.facts(), session.aggregates().vitals(MIO)
    vitals.die_on_the_spot(facts.now(), WhereItHappened.to(PersonBody(MIO), facts))
    WorldCatchesUpWithDeaths.catch_up({MIO: vitals.life_state()}, facts, session.aggregates())


@pytest.mark.parametrize("departed_persons_act", [True, False])
class TestToldToTheDead:
    """死んだ本人にだけ、死んだことが 1 回届くことを、去った人が動く世界と動かない世界で保証する (#2699)。"""

    def test_sayo_is_told_once_when_the_grace_runs_out(self, departed_persons_act: bool) -> None:
        """倒れたサヨには、猶予のあいだは何も届かず、使い切ったときに「あなたは倒れて動けないまま、息を引き取った。」が 1 回届く。そのあと時間が進んでも増えず、ほかの 7 人には届かない。"""
        world = _World(departed_persons_act=departed_persons_act)
        world.faints(SAYO)
        world.passes_ticks(1)
        before = world.observations.templates_of(SAYO)

        world.passes_ticks(3)

        assert _OWN_DEATH not in before
        assert world.observations.templates_of(SAYO).count(_OWN_DEATH) == 1
        for other in (HARU, GEN, NATSU, AKI, FUYU, MIO, KAI):
            assert _OWN_DEATH not in world.observations.templates_of(other)

    def test_two_dying_in_the_same_tick_are_each_told(self, departed_persons_act: bool) -> None:
        """サヨとナツが同じ巡りに猶予を使い切ると、それぞれに自分のことが 1 回だけ届く。"""
        world = _World(departed_persons_act=departed_persons_act)
        world.faints(SAYO)
        world.faints(NATSU)

        world.passes_ticks(2)

        for person in (SAYO, NATSU):
            assert world.observations.templates_of(person).count(_OWN_DEATH) == 1

    def test_mio_killed_in_pitch_dark_is_told(self, departed_persons_act: bool) -> None:
        """真っ暗な縦穴でその場で死んだミオにも、暗さによらず「あなたはその場で息絶えた。」が 1 回届く。"""
        world = _World(departed_persons_act=departed_persons_act)

        world.scope.run(_mio_is_killed)
        world.passes_ticks(3)

        told = world.observations.templates_of(MIO)
        assert (told.count(_OWN_DEATH_AT_ONCE), _OWN_DEATH in told) == (1, False)

    def test_other_bodily_feelings_still_do_not_reach_the_dead(self, departed_persons_act: bool) -> None:
        """死んだサヨに、体の具合の刺激 (目が覚めた、など) を渡しても届かない。届くのは自分が死んだことだけ。"""
        world = _World(departed_persons_act=departed_persons_act)
        world.dies_at_once(SAYO)
        waking = BodilyStimulus.on_waking(SAYO, TextWithUnassignedPeople("目が覚めた。"), WorldTick(1))

        perceived = world.scope.read(
            lambda facts: waking.perceived_in(
                perceiver_in_world(facts, SAYO, attentive=False), WorldPerceptionSenses(facts)
            )
        )

        assert perceived == NotPerceived(NotPerceivedReason.NOT_OWN_BODY)
