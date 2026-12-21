"""終了条件の種類ごとの必須フィールドの表に、漏れと重なりが無いことを保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.domain.player.enum.player_outcome_enum import PlayerOutcomeEnum
from ai_rpg_world.domain.world.value_object.spot_id import SpotId
from ai_rpg_world.domain.world_graph.enum.game_end_condition_type import GameEndConditionTypeEnum
from ai_rpg_world.domain.world_graph.exception.spot_graph_exception import (
    GameEndConditionValidationException,
)
from ai_rpg_world.domain.world_graph.value_object.game_end_condition import (
    GameEndCondition,
)

#: 条件型ごとに、構築時に埋まっていなければならないフィールド名。
#:
#: 以前ここは if/elif の列挙だった。列挙は **新しい条件型が else 側へ落ちて
#: 何も検査されないまま緑になる** ので、守備範囲が黙って縮む (#848 で実際に
#: 起きた)。表にしておけば、下の網羅テストが「表に無い条件型」を落とす。
#:
#: 表の値は ``test_omitting_a_required_field_is_rejected`` が実際に使う。
#: 「必須と書いたのに ``__post_init__`` が強制していない」状態を落とすため。
#: 書いただけで誰も読まない表は、いずれ実装と食い違って腐る。
_REQUIRED_END_CONDITION_FIELDS: dict[GameEndConditionTypeEnum, tuple[str, ...]] = {
    GameEndConditionTypeEnum.ALL_AT_SPOT: ("target_spot_id",),
    GameEndConditionTypeEnum.ANY_AT_SPOT: ("target_spot_id",),
    GameEndConditionTypeEnum.FLAG_SET: ("target_flag",),
    GameEndConditionTypeEnum.TICK_LIMIT: ("tick_limit",),
    GameEndConditionTypeEnum.SURVIVING_PLAYERS_WITH_STATE_AT_MOST: (
        "required_state",
        "max_surviving",
    ),
    GameEndConditionTypeEnum.SURVIVING_PLAYERS_WITH_STATE_AT_MOST_OTHER_STATE: (
        "required_state",
        "comparison_state",
    ),
    GameEndConditionTypeEnum.FLAGS_SET_AT_LEAST: ("required_flags", "min_set_count"),
    GameEndConditionTypeEnum.ALL_MEMBERS_HAVE_OUTCOME: ("required_outcome",),
}

#: 必須フィールドを埋めるための、型として妥当な最小の値。
#:
#: ``test_omitting_a_required_field_is_rejected`` が「1 つだけ欠く」ために使う。
#: 値の意味は問わない (欠落の検出を見ているので、通る値でありさえすればよい)。
_SAMPLE_END_CONDITION_VALUES: dict[str, object] = {
    "target_spot_id": SpotId(1),
    "target_flag": "sample_flag",
    "tick_limit": 10,
    "required_state": {"is_down": False},
    "max_surviving": 0,
    "comparison_state": {"role": "keeper"},
    "required_flags": ("sample_flag",),
    "min_set_count": 1,
    "required_outcome": PlayerOutcomeEnum.RESCUED,
}

#: 必須フィールドを持たない条件型と、持たなくて成立する理由。
#:
#: 上の表に空タプルで書くと「書き忘れ」と「本当に不要」が区別できないので、
#: 理由を書く場所を分けてある (``_ALLOWED_UNCONSUMED`` と同じ判断)。
_END_CONDITION_TYPES_WITHOUT_REQUIRED_FIELDS: dict[GameEndConditionTypeEnum, str] = {
    GameEndConditionTypeEnum.ALL_PLAYER_OUTCOMES_RESOLVED: (
        "全対象プレイヤーが終局結果へ確定したかだけを見る条件で、"
        "どこで・何を数えるかを条件側に書かない。指定する値が無いので"
        "必須フィールドも無い"
    ),
}


class TestGameEndConditionScenarioData:
    """GameEndCondition が、条件の種類ごとの必須フィールドを欠いたまま作れないことを保証する。"""

    def test_every_condition_type_is_covered_by_the_guard(self) -> None:
        """全 GameEndConditionTypeEnum メンバが必須フィールド表か例外表に載っている。

        条件型を足した人が表を更新しないと、必須フィールドの
        欠けが検査されないまま通る。ここで落として気づかせる。
        """
        covered = set(_REQUIRED_END_CONDITION_FIELDS) | set(_END_CONDITION_TYPES_WITHOUT_REQUIRED_FIELDS)
        missing = sorted(t.value for t in GameEndConditionTypeEnum if t not in covered)

        assert not missing, (
            "必須フィールド表に無い条件型があります。"
            "_REQUIRED_END_CONDITION_FIELDS に必須フィールドを足すか、"
            "必須フィールドが無いなら理由つきで "
            "_END_CONDITION_TYPES_WITHOUT_REQUIRED_FIELDS へ登録してください: "
            f"{missing}"
        )

    def test_guard_tables_do_not_overlap(self) -> None:
        """必須フィールド表と例外表に同じ条件型が両方載っていない。

        両方に書くと、必須フィールドを足しても例外表側が理由を主張し続け、
        どちらが本当の意図か読めなくなる。
        """
        both = sorted(
            t.value for t in _REQUIRED_END_CONDITION_FIELDS if t in _END_CONDITION_TYPES_WITHOUT_REQUIRED_FIELDS
        )

        assert not both, f"必須フィールド表と例外表の両方に載っています: {both}"

    def test_reasons_for_having_no_required_field_are_written(self) -> None:
        """例外表の理由が空文字列でない。

        理由を書く場所を分けても、空文字列や "TODO" で登録できるなら
        「登録すれば無検査で通る」抜け道が残る。中身の妥当さはレビューが
        見るしかないが、空であることは機械で落とせる。
        """
        blank = sorted(
            t.value for t, reason in _END_CONDITION_TYPES_WITHOUT_REQUIRED_FIELDS.items() if not reason.strip()
        )

        assert not blank, f"必須フィールドが無い理由が書かれていません: {blank}"

    @pytest.mark.parametrize(
        ("condition_type", "omitted"),
        [(t, field) for t, fields in _REQUIRED_END_CONDITION_FIELDS.items() for field in fields],
        ids=lambda v: v.value if isinstance(v, GameEndConditionTypeEnum) else str(v),
    )
    def test_omitting_a_required_field_is_rejected(
        self, condition_type: GameEndConditionTypeEnum, omitted: str
    ) -> None:
        """必須と宣言したフィールドを 1 つ欠くと GameEndCondition が構築を拒む。

        表に「必須」と書いただけで ``__post_init__`` が強制していなければ、
        シナリオ作者は値を書き忘れたまま run に入れる。表と実装の食い違いを
        ここで落とす。
        """
        kwargs = {
            field: _SAMPLE_END_CONDITION_VALUES[field]
            for field in _REQUIRED_END_CONDITION_FIELDS[condition_type]
            if field != omitted
        }

        with pytest.raises(GameEndConditionValidationException):
            GameEndCondition(condition_type=condition_type, **kwargs)
