"""倒れた人が猶予を使い切って死んだとき (PersonDiedEvent)、体のある場所の人に、目撃の規則どおりに死んだ文が届き、死んだ本人には届かないことを、確定したイベントを届ける配線の上で保証する。"""

from __future__ import annotations

from ai_rpg_world.being.contract.text_with_people import PersonInText
from ai_rpg_world.game_world.domain.perception.not_perceived_reason import NotPerceivedReason
from ai_rpg_world.game_world.domain.perception.perception_delivery_report import StimulusDeliveryResult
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

    def test_the_dead_herself_is_not_told(self) -> None:
        """死んだサヨ本人には、自分が死んだ文は届かない。去った人が動かない世界では、死んだ人はもともと受け取る人に入らない (本人に渡さない決まりは TestSeenByTheDeparted が見張る)。"""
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
    """死んだ人が去った人として残る世界 (departed_persons_act) で、先に死んだ人には見え、死んだ本人には届かないことを保証する。"""

    def test_haru_already_departed_sees_sayo_die(self) -> None:
        """広場で先に死んで去った人になったハルには、サヨが死んだ文が名前で届く。"""
        world = _World(departed_persons_act=True)
        world.dies_at_once(HARU)
        world.faints(SAYO)

        world.passes_ticks(2)

        assert _DIED in world.observations.templates_of(HARU)

    def test_sayo_departing_does_not_see_her_own_death(self) -> None:
        """死んで去った人として同じ広場に置かれるサヨ本人には、自分が死んだ文は届かない。"""
        world = _World(departed_persons_act=True)
        world.faints(SAYO)

        world.passes_ticks(2)

        assert _DIED not in world.observations.templates_of(SAYO)
        assert SAYO not in world.report_of_the_death().perceived_by
