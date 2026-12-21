"""会議中は、会議でできることだけを tool として出すことを保証する。

会議と投票 (docs/memory_system/meeting_and_voting_design.md) の PR 3。

## なぜ tool を外すのか (前提条件で弾くのではなく)

全 interaction に「会議中は不可」を書いて回ると、宣言の重複がシナリオ中に
散らばる。しかも LLM から見て「選べるのに必ず失敗する手」が並ぶことになり、
#860 で潰した「使えない候補を試し続ける」形をそのまま再生産する。

## prefix cache との関係

`design_decisions.md` #1 が禁じているのは「毎 tick 変わる動的注入」で、
フェーズ境界でだけ変わるのは対象外である (コストの判断であって正しさの
判断ではない)。そのうえで被害を抑えるため、**全フェーズ共通の tool を先に
置く**。会議で落ちるのは後ろのブロックだけになり、先頭の共通部分は
キャッシュに残る (reason-first が `assess_situation` を末尾に置いたのと
同じ技法)。
"""

from __future__ import annotations

#: 会議中でも使える tool。話す・聞く・待つと、手当てと、記憶系。
#:
#: tend_to_player が入っているのは #864 のマージ後レビューの結果。倒れて
#: いる相手を報告すると全員がその場所に集まるのに、手当てだけできない
#: 状態だった (test_meeting_does_not_outlive_rescue.py を参照)。
_MEETING_ALLOWED = {"speak", "listen", "wait", "tend_to_player"}

#: 会議中は出さない tool (物理的な行為)。
_FREE_ROAM_ONLY = {
    "travel_to",
    "set_sub_location",
    "explore",
    "interact",
    "use_item",
    "drop_item",
    "pickup_item",
    "give_item",
    "attack",
    "report_body",
}

#: 会議中は出さないが、**シナリオが宣言したときだけ**出る tool。
#:
#: このシナリオには商人の宣言も市場の宣言も無いので自由時間でも並ばない。
#: 売買は会議中に出さない (その場で選べない対象は並べない規約)。
#: 「自由時間には必ず出る」の集合とは分けておかないと、シナリオを
#: 差し替えたときに落ちる。分類の網羅だけがこちらを見る。
_FREE_ROAM_ONLY_WHEN_DECLARED = {
    "buy_item",
    "sell_item",
    # 人同士の取引も、宣言した世界の自由時間にだけ出る。
    "trade_offer",
    "trade_accept",
    "trade_decline",
    # 市場も、板を宣言した世界の自由時間にだけ出る。会議中に板を触れると、
    # 議論の場から抜けて売り買いを始められてしまう。
    "market_list_item",
    "market_view",
    "market_buy",
    "market_reprice",
    "market_cancel",
    "market_bid",
    "market_sell",
}


class TestEveryToolIsExplicitlyClassified:
    """すべての spot tool が、3 分類のどれかに明示的に入っている。

    実装の free_roam_only は「共通でも会議専用でもないもの全部」という
    引き算で決まる。放っておくと、**今後追加される tool は自動的に会議中は
    非露出になる**。安全側ではあるが、「会議でも使えるべき tool」を足した
    人が気づけない。分類の宣言を強制して、足した人が必ず判断するようにする
    (#859 と同じ形)。
    """

    def test_no_tool_is_left_unclassified(self) -> None:
        """3 分類のどれにも入っていない tool は無い。

        落ちたら、増やした tool を _MEETING_ALLOWED か _FREE_ROAM_ONLY の
        どちらかに書き足す。**どちらでもよいから片方に書く**のではなく、
        会議中にその手を使わせるべきかを決めてから書く。
        """
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            get_spot_graph_specs,
        )

        exposed = {defn.name for defn, _ in get_spot_graph_specs()}
        classified = _MEETING_ALLOWED | _FREE_ROAM_ONLY | _FREE_ROAM_ONLY_WHEN_DECLARED | {"vote"}

        assert not (exposed - classified)

    def test_the_classification_does_not_name_tools_that_vanished(self) -> None:
        """消えた tool 名が分類に残り続けない。

        残っていると、分類表を読んだ人が「会議中も使える」と誤解する。
        """
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            get_spot_graph_specs,
        )

        exposed = {defn.name for defn, _ in get_spot_graph_specs()}
        classified = _MEETING_ALLOWED | _FREE_ROAM_ONLY | _FREE_ROAM_ONLY_WHEN_DECLARED | {"vote"}

        assert not (classified - exposed)
