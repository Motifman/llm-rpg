"""対人行為に再使用間隔を置けることを保証する。

## なぜ要るか

実 run 008 で、インポスターが tick 4 と tick 6 で連続殺害して tick 7 に
終わった。**歩ける速さで殺し続けられる。** クルーは死体を見つける前に数を
減らされ、通報も会議も起きなかった。

本家 (Among Us) には殺害の間隔がある。

## 「キルのクールダウン」を作らない

engine が知っているのは「宣言された対人行為」までで、そのうちどれが殺しか
は知らない。知らせると、殺しのある世界とない世界で engine が分岐を持つ。
どの行為に間隔を置くかはシナリオが決める。

    { "action_name": "strike_down", "cooldown_ticks": 5 }

## 成功したときだけ起点が動く

空振りで待たされると、**前提条件を確かめる行動そのものが罰になる**。
「暗くないので襲えなかった」で 5 tick 封じられると、条件を試せなくなる。

## 行から消さない

「暗い場所のみ」と同じく、いま満たしていない条件もヒントとして書く。
消すと、いつ解禁されるか分からず毎 tick 試して無駄手になる (#860)。
自分の待ち時間は自分が知っている事実なので、出しても漏れない。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_rpg_world.application.world_graph.interaction_cooldown_store import (
    InteractionCooldownStore,
)
from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.domain.world_graph.enum.interaction_cooldown_scope import (
    InteractionCooldownScope,
)
from ai_rpg_world.infrastructure.scenario.scenario_loader import (
    ScenarioLoader,
    ScenarioLoadError,
)

_DRILL = Path(__file__).resolve().parents[2] / "data" / "scenarios" / "station_drill.json"

_MORI, _SENA, _KUZE = PlayerId(1), PlayerId(2), PlayerId(3)

#: station_drill が宣言している間隔。
#:
#: 5 から 15 に伸ばした。run 010 の殺害間隔は 6 と 8 で、**5 では一度も
#: 引っかからなかった** (縛りとして働いていなかった)。1 人あたり 0.3〜1.2 手/tick
#: しか動けないので、5 tick では死体を見つける手番すら回ってこない。
_DECLARED_COOLDOWN = 15


class TestTheDeclarationIsChecked:
    """書き方の間違いを読み込み時に落とす。"""

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(-1, id="negative"),
            pytest.param(True, id="a_boolean"),
            pytest.param("5", id="a_string"),
        ],
    )
    def test_a_malformed_value_is_rejected(self, tmp_path, value) -> None:
        """負の値・真偽値・文字列は拒否する。

        真偽値を弾くのは、`true` と書いて 1 tick になると**書いた人の意図と
        結果が食い違う**ため。
        """
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        for interaction in raw["player_interactions"]:
            if interaction["action_name"] == "strike_down":
                interaction["cooldown_ticks"] = value
        path = tmp_path / "bad.json"
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

        with pytest.raises(ScenarioLoadError):
            ScenarioLoader().load_from_file(path)

    def test_zero_is_allowed(self, tmp_path) -> None:
        """0 は正当な宣言 (制限しない)。"""
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        for interaction in raw["player_interactions"]:
            interaction["cooldown_ticks"] = 0
        path = tmp_path / "zero.json"
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

        scenario = ScenarioLoader().load_from_file(path)

        assert all(i.cooldown_ticks == 0 for i in scenario.player_interactions)

    def test_the_drill_declares_one(self) -> None:
        """station_drill が実際に宣言している。

        tmp_path の書き換えだけで通ると、**本物のシナリオに入れ忘れていても
        緑になる**。
        """
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        declared = {i["action_name"]: i.get("cooldown_ticks", 0) for i in raw["player_interactions"]}

        assert declared["strike_down"] == _DECLARED_COOLDOWN

    @pytest.mark.parametrize(
        "value",
        [
            pytest.param("", id="empty"),
            pytest.param("   ", id="whitespace"),
            pytest.param(123, id="not_a_string"),
            pytest.param("object:1:strike", id="reserved_prefix"),
        ],
    )
    def test_a_malformed_cooldown_group_is_rejected(self, tmp_path, value) -> None:
        """空値・非文字列・物体用の予約接頭辞は読み込み時に拒否する。

        待ち時間のキーは snapshot に残る。曖昧な値や対人・物体で衝突する値を
        受け入れると、再開後だけ別の行為が待たされる静かな失敗になる。
        """
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        next(interaction for interaction in raw["player_interactions"] if interaction["action_name"] == "strike_down")[
            "cooldown_group"
        ] = value
        path = tmp_path / "bad_group.json"
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

        with pytest.raises(ScenarioLoadError, match="cooldown_group"):
            ScenarioLoader().load_from_file(path)

    def test_an_ordinary_cooldown_group_is_loaded(self, tmp_path) -> None:
        """通常の文字列は、InteractionDef の共有待ち時間キーとして残る。"""
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        next(interaction for interaction in raw["player_interactions"] if interaction["action_name"] == "strike_down")[
            "cooldown_group"
        ] = "attack"
        path = tmp_path / "shared_group.json"
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

        scenario = ScenarioLoader().load_from_file(path)
        strike = next(
            interaction for interaction in scenario.player_interactions if interaction.action_name == "strike_down"
        )

        assert strike.cooldown_group == "attack"

    def test_an_unknown_cooldown_scope_is_rejected(self, tmp_path) -> None:
        """未知の共有単位は actor へ縮退せず、シナリオ読み込み時に拒否する。"""
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        terminal = next(item for item in raw["item_specs"] if item["id"] == "control_terminal")
        terminal["interactions"][0]["cooldown_scope"] = "team"
        path = tmp_path / "bad_scope.json"
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

        with pytest.raises(ScenarioLoadError, match="cooldown_scope"):
            ScenarioLoader().load_from_file(path)


class TestTheStoreItself:
    """store 単体の決まり。"""

    def test_the_first_use_never_waits(self) -> None:
        """一度も使っていなければ待たない。

        「使ったことがない」と「待っている」を同じ扱いにすると、開始直後に
        誰も動けなくなる。
        """
        store = InteractionCooldownStore()

        assert (
            store.remaining_ticks(
                _KUZE,
                "strike_down",
                cooldown_ticks=5,
                current_tick=0,
                scope=InteractionCooldownScope.ACTOR,
            )
            == 0
        )

    def test_a_tick_going_backwards_does_not_wait_forever(self) -> None:
        """現在 tick が記録より前に戻っていたら待たせない。

        snapshot の取り違えなどで起きうる。負の残りを返して**永遠に待たせる**
        より、使える側に倒して行動として観測できるようにする。
        """
        store = InteractionCooldownStore()
        store.record_success(
            _KUZE,
            "strike_down",
            100,
            scope=InteractionCooldownScope.ACTOR,
        )

        assert (
            store.remaining_ticks(
                _KUZE,
                "strike_down",
                cooldown_ticks=5,
                current_tick=10,
                scope=InteractionCooldownScope.ACTOR,
            )
            == 0
        )

    def test_restoring_replaces_instead_of_merging(self) -> None:
        """復元は差し替えで、追記ではない。

        追記だと、復元前に走った tick の記録が混ざって**再開後だけ間隔が
        伸びる**。
        """
        store = InteractionCooldownStore()
        store.record_success(
            _KUZE,
            "strike_down",
            50,
            scope=InteractionCooldownScope.ACTOR,
        )

        store.replace_all([(int(_MORI), "strike_down", 3)])

        assert store.last_success_tick(_KUZE, "strike_down") is None
        assert store.last_success_tick(_MORI, "strike_down") == 3
