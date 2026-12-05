"""獣の傷の具合の境と文、していることの文が、HP と状態から場面に出す文を選び、崩れた宣言を断ることを保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.declaration.monster import (
    MonsterDoingTexts,
    MonsterHealthTexts,
    MonsterHealthTier,
)
from ai_rpg_world.game_world.domain.exception.monster_exception import MonsterHealthTiersException
from ai_rpg_world.game_world.domain.monster import Investigating, Resting, Returning
from ai_rpg_world.game_world.domain.value_object import DescriptionText, HitPoints, Rate, SpotId, WorldTick


def _health(*tiers: tuple[float, str]) -> MonsterHealthTexts:
    return MonsterHealthTexts(tuple(MonsterHealthTier(Rate(at), DescriptionText(text)) for at, text in tiers))


_THREE_TIERS = ((0.7, "健康"), (0.3, "傷を負っている"), (0.0, "瀕死"))


class TestMonsterHealthTexts:
    """MonsterHealthTexts.text_of が、HP の割合がその境以上になる最も高い段の文を選ぶことを保証する。"""

    @pytest.mark.parametrize(
        ("current", "expected"),
        [(60, "健康"), (42, "健康"), (41, "傷を負っている"), (18, "傷を負っている"), (17, "瀕死"), (1, "瀕死")],
    )
    def test_text_is_the_highest_tier_the_hit_points_reach(self, current: int, expected: str) -> None:
        """最大 60 の獣は、42 (7 割) 以上で「健康」、18 (3 割) 以上で「傷を負っている」、それより下で「瀕死」。"""
        assert _health(*_THREE_TIERS).text_of(HitPoints(current, 60)) == DescriptionText(expected)

    @pytest.mark.parametrize(
        "tiers",
        [
            (),
            ((0.7, "健康"), (0.3, "傷を負っている")),
            ((0.7, "健康"), (0.7, "傷を負っている"), (0.0, "瀕死")),
            ((0.3, "傷を負っている"), (0.7, "健康"), (0.0, "瀕死")),
        ],
    )
    def test_tiers_must_fall_strictly_down_to_zero(self, tiers: tuple[tuple[float, str], ...]) -> None:
        """段が無い・0 の段が無い・境が重なる・高い順に並んでいない宣言は MonsterHealthTiersException で断る。"""
        with pytest.raises(MonsterHealthTiersException):
            _health(*tiers)


class TestMonsterDoingTexts:
    """MonsterDoingTexts.text_of が、獣の状態ごとに書いた、いましていることの文を返すことを保証する。"""

    def test_resting_monster_is_described_with_the_resting_text(self) -> None:
        """休んでいる (Resting) 獣は、resting に書いた「眠っている」で描かれる。"""
        doing = MonsterDoingTexts(
            resting=DescriptionText("眠っている"),
            investigating=DescriptionText("辺りを嗅ぎ回っている"),
            chasing=DescriptionText("こちらを睨んでいる"),
            searching=DescriptionText("何かを探している"),
            returning=DescriptionText("去ろうとしている"),
            fleeing=DescriptionText("逃げようとしている"),
        )

        assert doing.text_of(Resting()) == DescriptionText("眠っている")

    def test_investigating_and_returning_monsters_are_described_with_their_texts(self) -> None:
        """調べに行く (Investigating) 獣は investigating の「辺りを嗅ぎ回っている」、帰る (Returning) 獣は returning の「去ろうとしている」で描かれる。"""
        doing = MonsterDoingTexts(
            resting=DescriptionText("眠っている"),
            investigating=DescriptionText("辺りを嗅ぎ回っている"),
            chasing=DescriptionText("こちらを睨んでいる"),
            searching=DescriptionText("何かを探している"),
            returning=DescriptionText("去ろうとしている"),
            fleeing=DescriptionText("逃げようとしている"),
        )

        assert (doing.text_of(Investigating(SpotId("rest"), WorldTick(1))), doing.text_of(Returning())) == (
            DescriptionText("辺りを嗅ぎ回っている"),
            DescriptionText("去ろうとしている"),
        )
