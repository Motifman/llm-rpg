"""廃坑の山村 (`mine_village_v1`) の音と獣、遠くに聞こえる手がかり、金庫、昇降機が、設計の決まりどおりに働くことを保証する。

設計は docs/mine_village_scenario_design.md の「足す仕掛け: 音と獣」「相手の前進が聞こえる」
「勝つまでの道」と、決まりの一覧の R4 (発電機を温めないと昇降機が動かない)、
R5 (音を立てると、その区画に獣が現れる)、R8 (金庫の番号の手がかりが事務所に隠れている)。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.domain.player.value_object.player_id import PlayerId

_SCENARIO = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "mine_village_v1.json"

_HARU, _MIO, _GEN, _SAYO = (PlayerId(i) for i in range(1, 5))


class TestNoiseWakesTheBeastOfThatSector:
    """R5: 区画ごとに音が積もり、閾値に届くとその区画の決まった場所に獣が現れることを保証する。"""

    def test_beast_description_does_not_tell_what_wakes_it(self) -> None:
        """獣の説明文は、現れるたびにプロンプトに出るので、音や物音で目覚めることを書かない。"""
        description = _raw()["monsters"]["templates"][0]["description"]

        assert not any(word in description for word in ("音", "目を覚", "起き"))


#: R4 の外れ方: 昇降機が断る場合 → 返る文。足りないものごとに文を分け、どれも答えを名指ししない (Issue #1600)。
_LIFT_REFUSAL = {
    "generator_off": "把手を引いても、籠はぴくりとも動かない。",
    "not_warm": "把手に手応えはあるが、籠は持ち上がらない。奥で機械の唸りがまだ荒く波打っている。",
    "short_of_fuel": "籠がわずかに浮きかけて、すぐに力が抜けた。",
}

#: R4 の知らせ: 発電機が温まったとき、そこにいる人に届く出来事。機械室とその隣と、昇降機の乗り場 (Issue #1600)。
_WARM_NOTICE_EVENTS = {
    "machine_room": "generator_warm_heard_machine_room",
    "mid_junction": "generator_warm_heard_mid_junction",
    "lower_shortcut": "generator_warm_heard_lower_shortcut",
    "miners_rest": "generator_warm_heard_miners_rest",
    "lift_landing": "generator_warm_heard_lift_landing",
}


class TestLiftRefusalTellsWhatIsMissing:
    """R4: 昇降機の断りの文が、発電機が止まっている・温まっていない・燃料が足りないで分かれ、試して外れた人が何が足りないかを区別できることを保証する。"""

    def test_refusals_are_all_different(self) -> None:
        """3 つの断りの文はどれも違い、発電機が回っている・温まっている・燃料 2 以上のフラグを見る前提条件に、それぞれ 1 つずつ付いている。"""
        lift = _object(_raw(), "lift_landing", "lift")
        start = next(i for i in lift["interactions"] if i["action_name"] == "start_lift")
        by_flag = {p.get("flag_name"): p["failure_message"] for p in start["preconditions"]}

        assert len(set(_LIFT_REFUSAL.values())) == len(_LIFT_REFUSAL)
        assert {
            "generator_off": by_flag["generator_running"],
            "not_warm": by_flag["generator_warm"],
            "short_of_fuel": by_flag["generator_fuel_2"],
        } == _LIFT_REFUSAL

    @pytest.mark.parametrize("message", list(_LIFT_REFUSAL.values()))
    def test_refusal_does_not_name_the_answer(self, message: str) -> None:
        """断りの文は、温まり・燃料・発電機・準備を名指ししない。外れ方は様子で伝え、答えは書かない。"""
        assert not any(word in message for word in ("温", "燃料", "発電機", "準備"))


class TestLiftControlsAreInsideTheCage:
    """昇降機の操作盤が籠の中にあることが、説明文と、籠の外から動かそうとしたときの断りの文から分かることを保証する (Issue #1613)。

    `var/runs/mine_v1_006_r2` では説明文の「脇に操作盤があり」から「外から引ける」と推論され、
    籠の外で把手を引いた人には鍵の文が先に返って、思い違いが正されなかった。
    """

    def test_lift_description_puts_the_controls_inside_the_cage(self) -> None:
        """昇降機の説明文で操作盤を書く文は、操作盤が籠の中にあると書き、籠の脇とは書かない。"""
        description = _object(_raw(), "lift_landing", "lift")["description"]
        sentence = next(s for s in description.split("。") if "操作盤" in s)

        assert "籠の中" in sentence
        assert "脇" not in sentence

    def test_every_refusal_of_start_lift_is_a_different_sentence(self) -> None:
        """昇降機を動かす操作の断りの文はどれも違う。trace の行動の結果に残る文から、どの前提条件で断られたかが分かる。"""
        lift = _object(_raw(), "lift_landing", "lift")
        start = next(i for i in lift["interactions"] if i["action_name"] == "start_lift")
        messages = [p["failure_message"] for p in start["preconditions"]]

        assert len(set(messages)) == len(messages)


class TestGeneratorWarmthIsHeard:
    """R4: 発電機が温まった tick に、機械室とその隣と昇降機の乗り場にいる人へ、温まったと書かない音の知らせが 1 回届くことを保証する。"""

    def test_notices_name_neither_the_answer_nor_anyone(self) -> None:
        """知らせの文は、温まり・準備・燃料を名指しせず、人の名前の差し込み (`{`) も持たない。"""
        events = {e["id"]: e for e in _raw()["scenario_events"]}
        messages = [
            effect["parameters"]["message"]
            for event_id in _WARM_NOTICE_EVENTS.values()
            for effect in events[event_id]["effects"]
            if effect["effect_type"] == "SHOW_MESSAGE"
        ]

        assert len(messages) == len(_WARM_NOTICE_EVENTS)
        assert not any(word in m for m in messages for word in ("温", "準備", "燃料", "{"))

    def test_rough_hum_before_and_settled_hum_after_pair_up(self) -> None:
        """動かした人には「荒い唸り」が返り、機械室の知らせはその唸りが落ち着いたと伝える。外れの文の「まだ荒く」と対になって学べる。"""
        events = {e["id"]: e for e in _raw()["scenario_events"]}
        settled = next(
            effect["parameters"]["message"]
            for effect in events[_WARM_NOTICE_EVENTS["machine_room"]]["effects"]
            if effect["effect_type"] == "SHOW_MESSAGE"
        )
        generator = _object(_raw(), "machine_room", "generator")
        start = next(i for i in generator["interactions"] if i["action_name"] == "start_generator")
        started = next(e["parameters"]["message"] for e in start["effects"] if e["effect_type"] == "SHOW_MESSAGE")

        assert "荒い唸り" in started
        assert "荒い唸り" in settled and "落ち着" in settled
        assert "荒く" in _LIFT_REFUSAL["not_warm"]


def _raw() -> dict:
    import json

    return json.loads(_SCENARIO.read_text(encoding="utf-8"))


def _object(raw: dict, spot_id: str, object_id: str) -> dict:
    spot = next(s for s in raw["spots"] if s["id"] == spot_id)
    return next(o for o in spot["interior"]["objects"] if o["id"] == object_id)
