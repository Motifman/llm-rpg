"""MonsterPerceptions が行ごとに書けるものだけを受け取り、種類ごとの書き換えが書かなかった行を世界の既定から補うことを保証する。"""

from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.declaration.verb.monster_perceptions import (
    MonsterPerceptions,
    MonsterPerceptionsDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import PerceptionDeclaration
from ai_rpg_world.game_world.domain.exception.monster_declaration_exception import (
    MonsterPerceptionNotFittingException,
)
from ai_rpg_world.game_world.domain.perception.people_present import PeopleWhoWereThere
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.perception.where_it_happened import WhereItHappened
from ai_rpg_world.game_world.domain.value_object import (
    DisplayName,
    MonsterId,
    MonsterSpecId,
    PersonId,
    SpotId,
    WorldTick,
)
from ai_rpg_world.game_world.domain.whereabouts.location import AtSpot, OpenArea
from tests.game_world.support.verb_declarations_for_tests import lever_pulled_quietly, seen_clearly_only
from tests.game_world.support.world_design_for_tests import monster_perceptions

_BEAST = MonsterSpecId("mine_beast")


def _seen(witness: str) -> PerceptionDeclaration:
    return replace(lever_pulled_quietly(), witness=seen_clearly_only(witness))


class TestRowsNameOnlyWhatTheyCan:
    """MonsterPerceptions の行ごとに、文に書ける呼び名だけを受け取ることを保証する。"""

    def test_died_text_may_name_the_killer_and_the_beast(self) -> None:
        """死んだ文には、倒した人 {actor} と獣の呼び名 {monster} を書ける。"""
        replace(monster_perceptions(), died=_seen("{actor}の一撃で、{monster}が倒れた。"))

    def test_died_text_naming_a_target_is_refused(self) -> None:
        """死んだ文に相手 {target} を書くと、埋める人がいないので MonsterPerceptionNotFittingException で断る。"""
        with pytest.raises(MonsterPerceptionNotFittingException):
            replace(monster_perceptions(), died=_seen("{monster}が{target}の前で倒れた。"))

    def test_died_perception_with_a_target_text_is_refused(self) -> None:
        """死んだ文に相手が見る文 (target) を書くと、相手がいないので MonsterPerceptionNotFittingException で断る。"""
        died = replace(_seen("{monster}が倒れた。"), target=seen_clearly_only("目の前で獣が倒れた。"))
        with pytest.raises(MonsterPerceptionNotFittingException):
            replace(monster_perceptions(), died=died)

    def test_appeared_text_may_name_where_the_beast_came_from(self) -> None:
        """現れた文には、獣の呼び名 {monster} と来た場所 {origin} を書ける。"""
        replace(monster_perceptions(), appeared=_seen("{origin}から{monster}が来た。"))

    def test_appeared_text_naming_the_destination_is_refused(self) -> None:
        """現れた文に行き先 {destination} を書くと、MonsterPerceptionNotFittingException で断る。"""
        with pytest.raises(MonsterPerceptionNotFittingException):
            replace(monster_perceptions(), appeared=_seen("{monster}が{destination}に来た。"))

    def test_left_text_may_name_where_the_beast_went(self) -> None:
        """去った文には、獣の呼び名 {monster} と行き先 {destination} を書ける。"""
        replace(monster_perceptions(), left=_seen("{monster}が{destination}へ去った。"))

    def test_left_text_naming_who_killed_is_refused(self) -> None:
        """去った文に人 {actor} を書くと、獣のしたことには人がいないので MonsterPerceptionNotFittingException で断る。"""
        with pytest.raises(MonsterPerceptionNotFittingException):
            replace(monster_perceptions(), left=_seen("{actor}の前から{monster}が去った。"))


class TestRewriteOfOneKind:
    """MonsterPerceptionsDeclaration.over が、書いた行だけを差し替え、書かなかった行を世界の既定のまま残すことを保証する。"""

    def test_only_written_row_replaces_the_default(self) -> None:
        """died だけを書いた種類は、died が書いた文になり、appeared と left は世界の既定の文のまま。"""
        default = monster_perceptions()
        died = _seen("{monster}が静かになった。")

        rewritten = MonsterPerceptionsDeclaration(spec=_BEAST, died=died).over(default)

        assert (rewritten.appeared, rewritten.left, rewritten.died) == (default.appeared, default.left, died)

    def test_written_row_is_checked_like_the_default(self) -> None:
        """種類ごとに書いた appeared に {destination} を書くと、既定と同じく MonsterPerceptionNotFittingException で断る。"""
        with pytest.raises(MonsterPerceptionNotFittingException):
            MonsterPerceptionsDeclaration(spec=_BEAST, appeared=_seen("{monster}が{destination}に来た。"))


class TestKindsOfMonsterStimuli:
    """MonsterPerceptions の作る刺激が、起きたことの種類を持つことを保証する。種類で、届ける順と、ほかと重なっても届けるかが決まる (D2553)。"""

    def test_each_row_makes_its_own_kind(self) -> None:
        """獣が現れた・去った・襲った・逃げた・死んだの刺激が、それぞれの種類になる。"""
        rows = monster_perceptions()
        den, beast, called, at = SpotId("den"), MonsterId("beast_1"), DisplayName("坑道の獣"), WorldTick(3)
        sayo = PersonId("sayo")
        there = WhereItHappened(location=AtSpot(den, OpenArea()), present=PeopleWhoWereThere())

        stimuli = (
            *rows.appeared_at(den, DisplayName("坑道"), beast, called, at),
            *rows.left_from(den, DisplayName("坑道"), beast, called, at),
            *rows.attacked_at(there, sayo, beast, called, at),
            *rows.fled_at(there, beast, called, at),
            *rows.died_at(there, sayo, called, at),
        )

        assert [stimulus.delivery_rank().kind for stimulus in stimuli] == [
            StimulusKindInDeliveryOrder.MONSTER_APPEARED,
            StimulusKindInDeliveryOrder.MONSTER_LEFT,
            StimulusKindInDeliveryOrder.MONSTER_ATTACKED,
            StimulusKindInDeliveryOrder.MONSTER_FLED,
            StimulusKindInDeliveryOrder.MONSTER_DIED,
        ]
