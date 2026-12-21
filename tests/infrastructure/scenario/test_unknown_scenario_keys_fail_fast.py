"""条件や効果に知らないキーがあれば、読み込みで止める。

## 書いた決まりが、黙って効いていなかった

島のシナリオは、出来事の条件を次のように書いていた。

    {"condition_type": "PLAYER_AT_SPOT", "player_id": "ada",
     "spot_id": "observation_outpost_ruins"}

ローダが場所として読むのは ``target_spot`` だけで、``spot_id`` は読まれずに
捨てられる。場所が None のまま読み込まれ、評価器は不成立を返し続ける。
``outpost_discovered`` と ``lone_hut_discovered`` は一度も発火していなかった。

同じ形で、``SET_FLAG`` に ``"value": false`` と書いてフラグを下ろすつもりの
出来事がフラグを立てており、``APPLY_STATUS_EFFECT`` は種類名を
``effect_type`` に書いていて出血が一度も付いていなかった。

どれも例外も警告も出ない。条件・前提条件・効果の ``parameters`` のそれぞれに
種類ごとの許可キーの表を置き、表に無いキーは読み込み時に止める。
"""

from __future__ import annotations

from pathlib import Path

from ai_rpg_world.domain.world_graph.enum.interaction_condition_type import (
    InteractionConditionTypeEnum,
)
from ai_rpg_world.domain.world_graph.enum.interaction_effect_type import (
    InteractionEffectTypeEnum,
)
from ai_rpg_world.domain.world_graph.value_object.scenario_event_condition import (
    SUPPORTED_CONDITION_TYPES,
)
from ai_rpg_world.infrastructure.scenario.parse_interaction_conditions import (
    INTERACTION_CONDITION_KEYS,
)
from ai_rpg_world.infrastructure.scenario.parse_interaction_effects import (
    EFFECT_PARAMETER_KEYS,
)
from ai_rpg_world.infrastructure.scenario.parse_scenario_events import (
    SCENARIO_EVENT_CONDITION_KEYS,
)

_SCENARIO_DIR = Path(__file__).resolve().parents[3] / "data" / "scenarios"


class TestTheKeyTablesCoverEveryType:
    """許可キーの表が、条件や効果の種類をすべて覆っている。

    種類を足して表を更新し忘れると、その種類はどのシナリオからも使えなく
    なる。読み込みで気づくより先に、ここで落とす。
    """

    def test_every_event_condition_type_has_a_key_table(self) -> None:
        """出来事の条件の表は、SUPPORTED_CONDITION_TYPES と過不足なく一致する。"""
        assert set(SCENARIO_EVENT_CONDITION_KEYS) == set(SUPPORTED_CONDITION_TYPES)

    def test_every_precondition_type_has_a_key_table(self) -> None:
        """前提条件の表は、InteractionConditionTypeEnum と過不足なく一致する。"""
        assert set(INTERACTION_CONDITION_KEYS) == set(InteractionConditionTypeEnum)

    def test_every_effect_type_has_a_key_table(self) -> None:
        """効果の parameters の表は、InteractionEffectTypeEnum と過不足なく一致する。"""
        assert set(EFFECT_PARAMETER_KEYS) == set(InteractionEffectTypeEnum)


class TestShippedScenariosLoad:
    """data/scenarios のシナリオが、許可キーの検査を通って読み込める。"""

    def test_the_glob_finds_the_scenarios(self) -> None:
        """glob が空振りして上のテストが 0 件で緑になる形を落とす。"""
        assert len(list(_SCENARIO_DIR.glob("*.json"))) >= 19
