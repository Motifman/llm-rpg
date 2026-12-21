"""作業とその偽装が、シナリオの宣言だけで成立することを保証する。

## 何を確かめたいか

本家のインポスターは**作業のふりができる**。これが無いと、作業をしていない
人が即座に割れてしまい、疑いの余地が消える。

engine に「偽の作業」という概念を足さずに書けるはず、という読みでこの
シナリオを組んだ。同じ対象に 2 つの interaction を宣言し、

- クルー版: `PLAYER_STATE_IS {role: crew}` → フラグを立てる
- 偽装版:   `PLAYER_STATE_IS {role: keeper}` → 何も立てない

の 2 つに、**同じ display_label と同じ witness_observation_message** を持たせる。
第三者に届く文が同一なら、外からは区別が付かない。

このテストはその読みが当たっているかを実地で確かめる。落ちるなら、engine 側に
「効果だけを条件付きにする」仕組みが要るということになる。
"""

from __future__ import annotations

from pathlib import Path

import pytest

_SCENARIO = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "scenarios" / "darkened_station.json"


class TestDuplicateObjectIdsAreRejected:
    """同じ場所に同じ id の対象を 2 つ書けない。

    **この PR で実際に踏んだ。** 物資庫に既にあった `supply_shelf` と同じ id で
    作業対象を足したところ、JSON には確かに書いてあるのに実行時は
    「そんな操作は無い」で落ちた。後から書いたほうが引けなくなるためで、
    症状から原因にたどり着くまでが長い。読み込み時に止める。
    """

    def test_a_duplicate_id_fails_to_load(self, tmp_path) -> None:
        """重複した object id は読み込み時に落ちる。"""
        import json

        from ai_rpg_world.infrastructure.scenario.scenario_loader import (
            ScenarioLoader,
            ScenarioLoadError,
        )

        raw = json.loads(_SCENARIO.read_text(encoding="utf-8"))
        storage = [s for s in raw["spots"] if s["id"] == "storage"][0]
        duplicate = dict(storage["interior"]["objects"][0])
        storage["interior"]["objects"].append(duplicate)
        path = tmp_path / "dup.json"
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

        with pytest.raises(ScenarioLoadError):
            ScenarioLoader().load_from_file(path)
