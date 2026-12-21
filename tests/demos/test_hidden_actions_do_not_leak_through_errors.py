"""伏せた操作の名前が、間違えたときの案内から漏れない。

## 片側で消して、隣で教えていた

役割で弾かれる候補は、候補一覧から**行ごと**落としている。「いまできない」に
回すだけでは**その操作が存在すること**が伝わるためで、偽装版 (``_pretend``)
の仕組みはこの隠蔽の上に成り立っている。

その隣で、操作名を間違えたときの案内が全操作をそのまま並べていた。

    このオブジェクトには 'examine' という操作がありません。
    利用可能な操作: log_weather, log_weather_2, log_weather_3, log_weather_pretend

実 run 011 で、この漏れは**実際に使われた**。

    t24 ハギ (クルー) が操作名を間違える
         → 案内に count_supplies_pretend が出る
    t26 ハギが count_supplies_pretend を呼ぶ
    t28 ハギが別のオブジェクトへ check_generator_pretend を呼ぶ

**偽装版という仕組みそのものを学習している。** クルーがこれを知る手段は
本来無い。

## 案内そのものは消さない

一覧を消すと、``examine`` のような発明された名前から正しい名前へ戻る道が
無くなる。実 run 011 では 12 件がこの案内に助けられている。消すのではなく、
**その人に見えている操作だけを並べる**。
"""

from __future__ import annotations


class TestEveryHiddenConditionIsDeliberatelyClassified:
    """伏せる条件が「誰について訊いているか」を、全件ぶん決めてある。"""

    def test_no_hidden_condition_is_left_unclassified(self) -> None:
        """伏せる条件はすべて、行為者向きか相手向きかが決まっている。

        行為者の state で判定してよいのは**行為者について訊く条件だけ**。
        相手について訊く条件で絞ると、相手の伏せた役割で一覧の中身が変わり、
        **誰がどちら側かが読めてしまう**。

        分類漏れがあると、新しい条件が既定でどちらかに倒れて静かに壊れる。
        ここで全件を突き合わせる。
        """
        from ai_rpg_world.application.world_graph.hidden_interaction_filter import (
            _ACTOR_SCOPED_HIDDEN,
        )
        from ai_rpg_world.domain.world_graph.enum.interaction_condition_visibility import (  # noqa: E501
            CONDITION_VISIBILITY,
            ConditionVisibility,
        )

        hidden = {
            ctype for ctype, visibility in CONDITION_VISIBILITY.items() if visibility is ConditionVisibility.HIDDEN
        }
        # 相手について訊く条件は名前で見分けられる。ここに漏れがあれば
        # 分類の見直しが要る。
        target_scoped = {c for c in hidden if c.value.startswith("TARGET_")}

        assert _ACTOR_SCOPED_HIDDEN <= hidden
        assert not (_ACTOR_SCOPED_HIDDEN & target_scoped), "相手について訊く条件を、行為者の state で判定してはいけない"
        assert hidden - target_scoped == _ACTOR_SCOPED_HIDDEN, (
            f"行為者について訊く伏せた条件が増えている。未分類: {hidden - target_scoped - _ACTOR_SCOPED_HIDDEN}"
        )
