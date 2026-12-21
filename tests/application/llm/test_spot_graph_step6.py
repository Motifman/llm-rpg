"""Step 6: スポットグラフ用フォーマッタ・ツールカタログ・UiContextBuilder のスモークテスト"""

from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import get_spot_graph_specs


def test_get_spot_graph_specs_exposes_the_expected_tools() -> None:
    """spot_graph 系ツールの顔ぶれを検証する。

    **件数はテスト名にも assert にも書かない。** ツールを 1 つ足すたびに
    リネームと数値更新が要るうえ、「14 個ある」は「正しい 14 個がある」を
    保証しない。名前の集合で見れば、増減も入れ替わりも同じ 1 つの assert が
    捕まえる (PR #858 で世界 snapshot の同型の写経を消したのと同じ判断)。

    変遷:
    - Issue #264 後続: SAY/WHISPER を統合し 1 つの speech_speak に減って 10
    - drop/pickup 導入: spot_graph_drop_item / spot_graph_pickup_item の 2 つが
      増えて 12
    - give 導入: spot_graph_give_item が 1 つ増えて 13
    - PR 5b: spot_graph_give_items (batch) が 1 つ増えて 14
    - Issue #621 Phase 3b: spot_graph_tend_to_player (= 介抱) が 1 つ増えて 15
    - PR-α (Y_after_pr639_640 後続): give_items を廃止し give_item を
      batch-always (gives 配列常時) に統合 → 14 に戻る
    - 経済統合 Phase 2: trade_offer / trade_accept / trade_decline が増える。
      露出は player_trade の宣言を見る ToolExposure が決める
    - 経済統合 Phase 3: market_view / market_list_item / market_buy / market_reprice /
      market_cancel が増える。露出は market の宣言を見る ToolExposure が決める
    - 経済統合 Phase 1: buy_item / sell_item が増える。ここに在るのは
      「定義がある」だけで、実際に出るかは商人の宣言を見る ToolExposure が
      決める (宣言の無い世界では露出しない)
    """
    specs = get_spot_graph_specs()
    names = {s[0].name for s in specs}
    assert names == {
        "travel_to",
        "set_sub_location",
        "explore",
        "interact",
        "use_item",
        "drop_item",
        "pickup_item",
        "give_item",
        "buy_item",
        "sell_item",
        "trade_offer",
        "trade_accept",
        "trade_decline",
        "market_view",
        "market_list_item",
        "market_buy",
        "market_reprice",
        "market_cancel",
        "market_bid",
        "market_sell",
        "attack",
        "listen",
        "wait",
        "tend_to_player",
        "vote",
        "report_body",
        "speak",
    }
    # PR-CC: spot_graph_ prefix 廃止 → bare 名
    # PR-DD: speech_speak → speak
    # PR-α: give_items 廃止 (give_item に batch 統合)
    assert "travel_to" in names
    assert "set_sub_location" in names
    assert "explore" in names
    assert "interact" in names
    assert "use_item" in names
    assert "drop_item" in names
    assert "pickup_item" in names
    assert "give_item" in names
    assert "wait" in names
    assert "attack" in names
    assert "listen" in names
    assert "tend_to_player" in names
    assert "speak" in names
    # 旧 say / whisper は廃止
    assert "speech_say" not in names
    assert "speech_whisper" not in names
    # PR-α: give_items は削除
    assert "give_items" not in names


def test_listen_description_excludes_other_player_speech() -> None:
    """Issue #269 第17回所見: LLM が listen を「他人の声を聞き直すツール」と誤用
    していたため、description に『他プレイヤーの発話は対象外』と『聞き直しは
    できない』を明示する。"""
    specs = get_spot_graph_specs()
    listen_def = next(d for d, _ in specs if d.name == "listen")
    desc = listen_def.description
    # 環境音観測である旨を明示
    assert "環境音" in desc
    # 他プレイヤーの発話 (speak) は対象外
    assert "speak" in desc
    assert "他プレイヤー" in desc
    assert "聞こえない" in desc
    # 後追いで聞き直すことはできない
    assert "聞き直す" in desc


def test_spot_graph_specs_use_labels_not_ids() -> None:
    specs = get_spot_graph_specs()
    for defn, _ in specs:
        props = defn.parameters.get("properties", {})
        assert "destination_spot_id" not in props, f"{defn.name} should not expose raw IDs"
        assert "object_id" not in props, f"{defn.name} should not expose raw IDs"
        assert "sub_location_id" not in props, f"{defn.name} should not expose raw IDs"


def test_spot_graph_specs_require_inner_thought() -> None:
    """全ツールに inner_thought があり、required に含まれる。"""
    specs = get_spot_graph_specs()
    for defn, _ in specs:
        req = defn.parameters.get("required") or []
        props = defn.parameters.get("properties") or {}
        assert "inner_thought" in props, defn.name
        assert "inner_thought" in req, defn.name
