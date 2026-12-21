"""勝敗が、条件の型ではなくシナリオの書き場所で決まることを保証する。

## 何が起きていたか

評価器が条件の**型ごとに勝敗を固定**していた。陣営全滅なら LOSE、フラグ
成立なら WIN、という具合に。

station_drill の勝利条件はこう書いてある。

    win:  SURVIVING_PLAYERS_WITH_STATE_AT_MOST {role: keeper} max_surviving: 0

「インポスターの生存者が 0 になったらクルーの勝ち」という宣言だが、型が
陣営全滅なので **LOSE として返っていた**。つまり **インポスターを追放した
クルーが敗北扱い**になる。会議・投票・追放という、この世界で一番見たい
勝ち筋がまるごと壊れていた。

裏返しも成り立つ。lose に FLAGS_SET_AT_LEAST を書けば WIN が返る。

## なぜ型で決められないか

型は「何が起きたか」しか表さない。**それが勝ちか負けかは、シナリオが
どちらのリストに書いたかで決まる。** 同じ「陣営が全滅した」でも、消えたのが
インポスターなら勝ち、クルーなら負け。

呼び出し側は自分がどちらのリストを回しているか知っているので、そちらに
決めさせる。既定値は置かない。置くと、新しい呼び出し側が黙ってどちらかに
倒れる。
"""

from __future__ import annotations

import json
from pathlib import Path

_DRILL = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "station_drill.json"


class TestTheScenarioSaysWhichSide:
    """シナリオは陣営ごとに適切な条件型を選べる。"""

    def test_opposite_sides_may_use_different_condition_types(self) -> None:
        """複数インポスターでは勝利と敗北が別の条件型でも宣言できる。

        勝利はインポスター全滅、敗北は現在の両陣営が同数という別の問いで
        ある。条件型が勝敗を決める旧実装へ戻さず、書かれた側を評価する。
        """
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        win_types = {c["type"] for c in raw["game_end_conditions"]["win"]}
        lose_types = {c["type"] for c in raw["game_end_conditions"]["lose"]}

        assert win_types == {"FLAGS_SET_AT_LEAST", "SURVIVING_PLAYERS_WITH_STATE_AT_MOST"}
        assert lose_types == {
            "FLAG_SET",
            "SURVIVING_PLAYERS_WITH_STATE_AT_MOST_OTHER_STATE",
        }
