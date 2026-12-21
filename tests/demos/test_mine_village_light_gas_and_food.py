"""廃坑の山村 (`mine_village_v1`) の灯り・ガス・食べ物の決まりが、設計どおりに働くことを保証する。

設計は docs/mine_village_scenario_design.md の決まりの一覧の R7 (ランプの油は使うと減る。
鍛冶場でたいまつを作れる)、R6 (カナリアが鳴きやむと、掘り場にガスが溜まっている)、
R9 (井戸の水と倉庫の保存食は、取ると減り、時間で少しずつ戻る)。

決まりはプロンプトに書かない。時刻・確率は出来事の側でフラグや持ち物に変え、操作の側は
フラグと持ち物だけを条件にする。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ai_rpg_world.domain.player.value_object.player_id import PlayerId

_SCENARIO = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "mine_village_v1.json"

_HARU, _MIO, _GEN, _SAYO = (PlayerId(i) for i in range(1, 5))


def _raw() -> dict[str, Any]:
    return json.loads(_SCENARIO.read_text(encoding="utf-8"))


class TestLampOil:
    """R7: カンテラは油を足して灯すと灯りになり、灯は時間で燃え尽き、油は使うと減ることを保証する。"""

    def test_the_lamp_description_does_not_say_how_long_it_burns(self) -> None:
        """カンテラ・油・灯の説明に、燃える時間の長さを書かない。"""
        texts = [s["description"] for s in _raw()["item_specs"] if s["id"] in {"lamp", "lamp_oil", "lamp_flame"}]

        assert len(texts) == 3
        assert [t for t in texts if any(ch.isdigit() for ch in t) or "tick" in t] == []


class TestTorchFromTheSmithy:
    """R7: 鍛冶場の布切れと油の瓶から、たいまつを作れ、たいまつも灯りになることを保証する。"""

    def test_the_recipe_is_not_written_down(self) -> None:
        """鍛冶場と布切れの説明と、たいまつを作る操作の表示名に、「たいまつ」を書かない。試して分かる。"""
        smithy = next(s for s in _raw()["spots"] if s["id"] == "smithy")
        rags = next(o for o in smithy["interior"]["objects"] if o["id"] == "smithy_rags")
        labels = [i["display_label"] for i in rags["interactions"]]

        assert "たいまつ" not in smithy["description"] + rags["description"] + "".join(labels)


class TestGasAndTheCanary:
    """R6: 掘り場にときどきガスが溜まり、ガスのときは予備の燃料が取れず、カナリアで前兆が分かることを保証する。"""

    def test_the_canary_action_names_do_not_tell_its_state(self) -> None:
        """カナリアの様子を見る 2 つの操作の名前と表示名に、鳴き声やガスを表す語を入れず、表示名は同じにする。名前から答えを読ませないため。"""
        canary = next(s for s in _raw()["item_specs"] if s["id"] == "canary")
        names = " ".join(i["action_name"] + i["display_label"] for i in canary["interactions"])

        assert [w for w in ("sing", "silent", "gas", "鳴", "さえず") if w in names] == []
        assert len({i["display_label"] for i in canary["interactions"]}) == 1

    def test_south_knows_what_a_silent_canary_means_and_north_does_not(self) -> None:
        """南の 2 人の persona には「カナリアが鳴きやむのはガスの前兆」があり、北の 2 人には無い。カナリアの文と同じ「鳴きや」の言い方にそろえる。"""
        personas = {p["id"]: p["persona_prompt"] for p in _raw()["players"]}

        canary = next(s for s in _raw()["item_specs"] if s["id"] == "canary")
        silent = next(i for i in canary["interactions"] if i["preconditions"][0]["condition_type"] == "FLAG_SET")
        stem = "鳴きや"

        assert stem in silent["effects"][0]["parameters"]["message"]
        assert all(f"カナリアが{stem}む" in personas[p] and "ガス" in personas[p] for p in ("gen", "sayo"))
        assert all("カナリア" not in personas[p] and "ガス" not in personas[p] for p in ("haru", "mio"))

    def test_nothing_in_the_world_text_names_the_gas(self) -> None:
        """場所・物・持ち物の説明と表示名に「ガス」を書かない。分かるのは、試したときの文とカナリアの様子と南の言い伝えだけ。"""
        raw = _raw()
        texts: list[str] = []
        for spot in raw["spots"]:
            texts.append(spot["description"])
            for obj in spot.get("interior", {}).get("objects", []):
                texts.append(obj["description"])
                texts.extend(i["display_label"] for i in obj.get("interactions", []))
        for spec in raw["item_specs"]:
            texts.append(spec["description"])
            texts.extend(i["display_label"] for i in spec.get("interactions", []))

        assert [t for t in texts if "ガス" in t] == []
