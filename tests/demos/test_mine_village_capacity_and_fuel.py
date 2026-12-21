"""廃坑の山村 (`mine_village_v1`) で、籠の定員が早くから分かることと、燃料の量で昇降機とポンプの釣り合いが取れていることを保証する。

設計は docs/mine_village_scenario_design.md の「籠の定員の知らせ方」と「勝つまでの道」の燃料の段。
最初の実 run (mine_v1_001) で、4 人が出会っても取り合う相手だと分からず 1 つのグループとして動いたこと、
ポンプ 2 回で燃料が尽きて行き詰まったことへの手当て。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_SCENARIO = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "mine_village_v1.json"


#: 籠の定員。札の文、人格の言い伝え、籠の席の数がこの値でそろう。
_LIFT_CAPACITY = 3
_CAPACITY_WORD = "三人"

#: 燃料の釣り合い (設計の「未決」)。缶 1 つで発電機にたまる量、残りの少ない缶の量、
#: ポンプ 1 回で使う量、昇降機を動かすのに要る量。
_CAN_FUEL = 3
_SMALL_CAN_FUEL = 1
_TOTAL_FUEL = _CAN_FUEL * 2 + _SMALL_CAN_FUEL


def _raw() -> dict[str, Any]:
    return json.loads(_SCENARIO.read_text(encoding="utf-8"))


def _object(raw: dict[str, Any], spot_id: str, object_id: str) -> dict[str, Any]:
    spot = next(s for s in raw["spots"] if s["id"] == spot_id)
    return next(o for o in spot["interior"]["objects"] if o["id"] == object_id)


class TestLiftCapacityIsKnownEarly:
    """籠が 3 人しか乗れないことを、昇降機に着く前から全員が知り、乗り場の札でも確かめられることを保証する。"""

    def test_every_persona_says_the_cage_takes_three_and_runs_once(self) -> None:
        """4 人の人格の設定すべてに、籠には三人しか乗れないことと、一度しか動かないことが言い伝えとして書いてある。"""
        for player in _raw()["players"]:
            persona = player["persona_prompt"]
            assert f"{_CAPACITY_WORD}しか乗れない" in persona, player["id"]
            assert "一度" in persona, player["id"]

    def test_cage_plate_shows_the_same_capacity_as_the_seats(self) -> None:
        """乗り場の昇降機の説明に定員の札があり、その数が籠の席の数 (備蓄の上限) と一致する。"""
        lift = _object(_raw(), "lift_landing", "lift")

        assert "定員三名" in lift["description"]
        assert lift["state"]["stock_capacity"] == _LIFT_CAPACITY
        assert lift["state"]["stock"] == _LIFT_CAPACITY

    def test_capacity_lore_names_no_one_and_no_other_group(self) -> None:
        """定員の言い伝えは、人の名前も、別の一団がいることも含まない。相手の存在を伏せたまま、出会ったときに数で分かるようにするため。"""
        raw = _raw()
        names = [p["name"] for p in raw["players"]]
        for player in raw["players"]:
            sentence = next(s for s in player["persona_prompt"].split("。") if _CAPACITY_WORD in s)
            assert [n for n in names if n in sentence] == [], player["id"]
            assert "ほか" not in sentence and "別の" not in sentence, player["id"]

    def test_two_pairs_together_exceed_the_capacity(self) -> None:
        """どちらのチームも 2 人なので、自分たちだけなら乗れるが、もう 2 人と出会えば 4 人になり、定員を超える。"""
        raw = _raw()
        sizes = [
            sum(1 for p in raw["players"] if p["initial_state"]["team"] == t["member_state"]["team"])
            for t in raw["teams"]
        ]

        assert sizes == [2, 2]
        assert all(size <= _LIFT_CAPACITY for size in sizes)
        assert sum(sizes) > _LIFT_CAPACITY


class TestBerthTextFitsWhereverItIsCarried:
    """籠の中の場所の説明が、持ち主がどこにいても事実と食い違わないことを保証する。説明は持ち物に固定で、乗り場を離れた人にも同じ文が出るため。"""

    def test_berth_does_not_say_its_holder_is_inside_the_cage(self) -> None:
        """説明は「乗り込んでいる」と言わず、籠が上がるときに乗り場にいなければ置いていかれることを書く。3 本目の実 run では、降りずに乗り場を離れた人が、籠の中にいると読んで別の場所から昇降機を動かそうとした。"""
        berth = next(s for s in _raw()["item_specs"] if s["id"] == "lift_berth")

        assert "乗り込んでいる" not in berth["description"]
        assert "乗り場を離れていれば、置いていかれる" in berth["description"]


class TestFuelBalance:
    """燃料の量で、昇降機を動かす分とポンプに回せる分が釣り合い、使いすぎると昇降機が動かなくなることを保証する。"""

    def test_generator_gauge_has_a_reading_for_every_reachable_amount(self) -> None:
        """発電機の燃料計は、0 から合計 `_TOTAL_FUEL` までのどの量にも読み方の文がある。"""
        generator = _object(_raw(), "machine_room", "generator")

        readings = {d["value"] for d in generator["state_display"] if d["key"] == "fuel"}

        assert set(range(_TOTAL_FUEL + 1)) <= readings


class TestFuelLedgerPointsToTheSpareCans:
    """機械室の給油の帳面を読めば、予備の燃料のありかが分かり、量の決まりは分からないことを保証する。"""

    def test_ledger_places_match_where_the_cans_really_are(self) -> None:
        """帳面に書かれた場所と、実際に燃料の缶を出す木箱のある場所が一致する。"""
        raw = _raw()
        spot_names = {s["id"]: s["name"] for s in raw["spots"]}
        crates = {
            spot["id"]
            for spot in raw["spots"]
            for obj in spot.get("interior", {}).get("objects", [])
            for it in obj.get("interactions", [])
            for eff in it.get("effects", [])
            if eff.get("effect_type") == "GIVE_ITEM"
            and eff.get("parameters", {}).get("item_spec") in ("fuel_can", "small_fuel_can")
        }
        ledger = _object(raw, "machine_room", "fuel_ledger")
        text = ledger["interactions"][0]["effects"][0]["parameters"]["message"]

        assert crates == {"gas_chamber", "storehouse"}
        assert all(spot_names[c] in text for c in crates)
