"""人が持つ属性の宣言が、条件評価まで届くことを保証する。

## なぜこの試験が要るか

実 run (v3.2 t24–t33) で、焼き手が摘み手に**窯の使い方を教える取引**を持ちかけ、
摘み手はそれを受けて待った。生業は変えられないので**永久に焼けない**。engine は
「足りない前提を先に満たすこと」と助言していた。**10 手番が消えた。**

物体には答えがある (#380: 待てば戻る / もう変わらない)。**人の側には無い。**

## この PR の範囲

**宣言とドメインの判定まで。表示は 1 ビットも変えない。**

`NEVER` を表示に反映するのは次の PR で、ここでは「宣言が判定に届いていること」と
「**届いても見え方が変わらないこと**」の両方を見る。後者が無いと、既存 run への
影響を切り分けられない。
"""

from __future__ import annotations

from typing import Any

from ai_rpg_world.domain.player.value_object.player_attribute_spec import (
    AttributeVisibility,
    ConditionSatisfiability,
    PlayerAttributeSpec,
    PlayerAttributeSpecs,
)


def _specs(**overrides: Any) -> PlayerAttributeSpecs:
    spec = PlayerAttributeSpec(
        name="trade",
        display_name="生業",
        visibility=AttributeVisibility.PUBLIC,
        mutable=overrides.get("mutable", False),
    )
    return PlayerAttributeSpecs(by_name={"trade": spec})


class TestWhatCannotBeChangedIsSaidToBeImpossible:
    """変えられない属性は、満たしていなければ永久に満たせない。"""

    def test_an_immutable_mismatch_is_never(self) -> None:
        """変えられない属性が食い違っていれば `NEVER`。"""
        assert _specs().satisfiability({"trade": "baker"}, {"trade": "picker"}) is ConditionSatisfiability.NEVER

    def test_a_mutable_mismatch_is_only_not_yet(self) -> None:
        """変えられる属性なら `NOT_YET` (まだ満たしていないだけ)。"""
        assert (
            _specs(mutable=True).satisfiability({"trade": "baker"}, {"trade": "picker"})
            is ConditionSatisfiability.NOT_YET
        )

    def test_a_match_is_satisfied_regardless(self) -> None:
        """満たしていれば、変えられるかに関係なく `SATISFIED`。"""
        for mutable in (True, False):
            assert (
                _specs(mutable=mutable).satisfiability({"trade": "baker"}, {"trade": "baker"})
                is ConditionSatisfiability.SATISFIED
            )

    def test_an_undeclared_attribute_stays_not_yet(self) -> None:
        """宣言の無い属性は従来どおり (**変えられる前提**)。

        **新しい規則を既定にしない。** 既定を変えると、過去の run と
        比べられなくなる。
        """
        assert (
            PlayerAttributeSpecs.empty().satisfiability({"trade": "baker"}, {"trade": "picker"})
            is ConditionSatisfiability.NOT_YET
        )

    def test_one_immutable_mismatch_makes_the_whole_thing_never(self) -> None:
        """複数の条件のうち 1 つでも変えられず食い違えば、全体が `NEVER`。

        残りが変えられても、**全体としては永久に満たせない**。
        """
        specs = PlayerAttributeSpecs(
            by_name={
                "trade": PlayerAttributeSpec("trade", "生業", AttributeVisibility.PUBLIC, mutable=False),
                "mood": PlayerAttributeSpec("mood", "機嫌", AttributeVisibility.PUBLIC, mutable=True),
            }
        )

        assert (
            specs.satisfiability(
                {"trade": "baker", "mood": "calm"},
                {"trade": "picker", "mood": "angry"},
            )
            is ConditionSatisfiability.NEVER
        )

    def test_an_unreadable_actor_is_not_declared_impossible(self) -> None:
        """行為者の状態が読めないときは `NOT_YET`。

        **分からないことを「永久に無理」と断定しない。** 断定すると、
        成立しうる行動を諦めさせる。`NEVER` に 2 種類 (本当に無理 /
        見えていない) を作らない。
        """
        assert _specs().satisfiability({"trade": "baker"}, None) is ConditionSatisfiability.NOT_YET
