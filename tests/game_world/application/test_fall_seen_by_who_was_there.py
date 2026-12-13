"""人が倒れたとき (PersonFellEvent)、体のある場所の人に、目撃の規則どおりに倒れた文が届き、倒れた本人には届かないことを、確定したイベントを届ける配線の上で保証する。"""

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

_FELL = "{actor}が倒れ、動かなくなった。"
_FELL_IN_THE_DARK = "暗がりで、誰かが倒れた。"


class _World(WorldOfEightPeople):
    def report_of_the_last_fall(self) -> StimulusDeliveryResult:
        return [
            result
            for report in self.reports.reports
            for result in report.stimuli
            if result.stimulus.text in (_FELL, _FELL_IN_THE_DARK)
        ][-1]


class TestSeenInTheSamePlace:
    """倒れた文が、体のある場所で見ていた人にだけ届くことを保証する。"""

    def test_haru_beside_sayo_sees_her_fall(self) -> None:
        """広場でサヨが倒れると、同じ広場のハルに「{actor}が倒れ、動かなくなった。」が届き、{actor} にはサヨの見た目が入る。"""
        world = _World()

        world.faints(SAYO)

        (fell,) = [body for body in world.observations.bodies_of(HARU) if body.template == _FELL]
        assert fell.people["actor"] == PersonInText(handle=1, appearance="sayo の見た目", visible_name=None)

    def test_the_fallen_herself_is_not_told(self) -> None:
        """倒れたサヨ本人には、自分が倒れた文は届かず、起きてから知る文としてもためない。気を失っているからではなく、本人には渡さない決まり (記録の理由「自分の行い」) で外れる。"""
        world = _World()

        world.faints(SAYO)

        fell = world.report_of_the_last_fall()
        assert _FELL not in world.observations.templates_of(SAYO)
        assert SAYO not in {*fell.perceived_by, *fell.kept_for}
        assert fell.missed_by[SAYO] is NotPerceivedReason.OWN_ACT

    def test_gen_in_another_place_is_not_told(self) -> None:
        """隣の広間のゲンには届かず、記録にも並ばない (届く見込みが無いので)。"""
        world = _World()

        world.faints(SAYO)

        fell = world.report_of_the_last_fall()
        assert _FELL not in world.observations.templates_of(GEN)
        assert GEN not in {*fell.perceived_by, *fell.kept_for, *fell.missed_by}

    def test_natsu_fainted_beside_her_neither_sees_nor_keeps_it(self) -> None:
        """同じ広場で先に気を失っていたナツには届かず、起きてから知る文も無いので、ためもしない (記録に「気を失っている」)。"""
        world = _World()
        world.faints(NATSU)

        world.faints(SAYO)

        fell = world.report_of_the_last_fall()
        assert NATSU not in {*fell.perceived_by, *fell.kept_for}
        assert fell.missed_by[NATSU] is NotPerceivedReason.UNCONSCIOUS


class TestSeenAsTheLightAllows:
    """倒れた文が、場所の明るさに応じて、名前・誰か分からない文・見えない、に分かれることを保証する。"""

    def test_in_the_dark_fuyu_sees_only_someone_fall(self) -> None:
        """暗い穴蔵でアキが倒れると、フユには誰か分からない「暗がりで、誰かが倒れた。」が届く。"""
        world = _World()

        world.faints(AKI)

        assert _FELL_IN_THE_DARK in world.observations.templates_of(FUYU)
        assert _FELL not in world.observations.templates_of(FUYU)

    def test_in_pitch_dark_kai_beside_her_does_not_see_it(self) -> None:
        """真っ暗な縦穴でミオが倒れても、同じ縦穴のカイには届かず、記録に理由「暗すぎる」が残る。"""
        world = _World()

        world.faints(MIO)

        assert world.observations.templates_of(KAI) == []
        assert world.report_of_the_last_fall().missed_by[KAI] is NotPerceivedReason.TOO_DARK


class TestSeenByTheDeparted:
    """死んだ人が去った人として残る世界 (departed_persons_act) で、先に死んだ人にも倒れたことが見えることを保証する。"""

    def test_haru_already_departed_sees_sayo_fall(self) -> None:
        """広場で先に死んで去った人になったハルには、サヨが倒れた文が名前で届く。"""
        world = _World(departed_persons_act=True)
        world.dies_at_once(HARU)

        world.faints(SAYO)

        assert _FELL in world.observations.templates_of(HARU)
