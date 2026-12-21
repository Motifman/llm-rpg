"""行動ツールの定義が、任意の一言 (``say_inline``) を同じ形で持つことを保証する (#404)。"""

from __future__ import annotations

from ai_rpg_world.application.llm.services.tool_catalog.say_inline import (
    SAY_INLINE_DEFAULT_DESCRIPTION,
    SAY_INLINE_MAX_LENGTH,
)
from ai_rpg_world.application.llm.tool_constants import (
    TOOL_NAME_SPEECH,
    TOOL_NAME_SPOT_GRAPH_ATTACK,
    TOOL_NAME_SPOT_GRAPH_BUY_ITEM,
    TOOL_NAME_SPOT_GRAPH_DROP_ITEM,
    TOOL_NAME_SPOT_GRAPH_EXPLORE,
    TOOL_NAME_SPOT_GRAPH_GIVE_ITEM,
    TOOL_NAME_SPOT_GRAPH_INTERACT,
    TOOL_NAME_SPOT_GRAPH_LISTEN,
    TOOL_NAME_SPOT_GRAPH_MARKET_BID,
    TOOL_NAME_SPOT_GRAPH_MARKET_BUY,
    TOOL_NAME_SPOT_GRAPH_MARKET_CANCEL,
    TOOL_NAME_SPOT_GRAPH_MARKET_LIST_ITEM,
    TOOL_NAME_SPOT_GRAPH_MARKET_REPRICE,
    TOOL_NAME_SPOT_GRAPH_MARKET_SELL,
    TOOL_NAME_SPOT_GRAPH_MARKET_VIEW,
    TOOL_NAME_SPOT_GRAPH_PICKUP_ITEM,
    TOOL_NAME_SPOT_GRAPH_REPORT_BODY,
    TOOL_NAME_SPOT_GRAPH_SELL_ITEM,
    TOOL_NAME_SPOT_GRAPH_SET_SUB_LOCATION,
    TOOL_NAME_SPOT_GRAPH_TEND_TO_PLAYER,
    TOOL_NAME_SPOT_GRAPH_TRADE_ACCEPT,
    TOOL_NAME_SPOT_GRAPH_TRADE_DECLINE,
    TOOL_NAME_SPOT_GRAPH_TRADE_OFFER,
    TOOL_NAME_SPOT_GRAPH_TRAVEL_TO,
    TOOL_NAME_SPOT_GRAPH_USE_ITEM,
    TOOL_NAME_SPOT_GRAPH_VOTE,
    TOOL_NAME_SPOT_GRAPH_WAIT,
)


class TestSayInlineMaxLength:
    """一言の長さの上限が、実測の段取りの発話を収めることを保証する。"""

    def test_cap_holds_a_typical_coordination_utterance(self) -> None:
        """実測の段取り発話が専用ターンへ戻らないよう、上限は speak 中央値 104 字を超える。"""
        assert SAY_INLINE_MAX_LENGTH >= 104


class TestSayInlineToolDef:
    """tool catalog 定義に say_inline が含まれている (回帰検知)。"""

    def _assert_say_inline_optional(self, definition) -> None:
        props = definition.parameters["properties"]
        assert "say_inline" in props
        assert "say_inline" not in definition.parameters["required"]
        assert props["say_inline"]["maxLength"] == SAY_INLINE_MAX_LENGTH

    def test_travel_definition_say_inline_optional_included(self) -> None:
        """travel to definition に say inline が optional で含まれる。"""
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            TRAVEL_TO_DEFINITION,
        )

        self._assert_say_inline_optional(TRAVEL_TO_DEFINITION)

    def test_give_item_definition_say_inline_optional_included(self) -> None:
        """give item definition に say inline が optional で含まれる。"""
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            GIVE_ITEM_DEFINITION,
        )

        self._assert_say_inline_optional(GIVE_ITEM_DEFINITION)

    def test_drop_item_definition_say_inline_optional_included(self) -> None:
        """drop item definition に say inline が optional で含まれる。"""
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            DROP_ITEM_DEFINITION,
        )

        self._assert_say_inline_optional(DROP_ITEM_DEFINITION)

    def test_pickup_item_definition_say_inline_optional_included(self) -> None:
        """pickup item definition に say inline が optional で含まれる。"""
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            PICKUP_ITEM_DEFINITION,
        )

        self._assert_say_inline_optional(PICKUP_ITEM_DEFINITION)

    # PR-ι (say_inline 拡張): interact / attack / use_item / tend_to_player
    # にも say_inline を追加。物語のコミュニケーションを豊かにするため。

    def test_interact_definition_say_inline_optional_included(self) -> None:
        """interact definition に say inline が optional で含まれる。"""
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            INTERACT_DEFINITION,
        )

        self._assert_say_inline_optional(INTERACT_DEFINITION)

    def test_attack_definition_say_inline_optional_included(self) -> None:
        """attack definition に say inline が optional で含まれる。"""
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            ATTACK_DEFINITION,
        )

        self._assert_say_inline_optional(ATTACK_DEFINITION)

    def test_use_item_definition_say_inline_optional_included(self) -> None:
        """use item definition に say inline が optional で含まれる。"""
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            USE_ITEM_DEFINITION,
        )

        self._assert_say_inline_optional(USE_ITEM_DEFINITION)

    def test_tend_player_definition_say_inline_optional_included(self) -> None:
        """tend to player definition に say inline が optional で含まれる。"""
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            TEND_TO_PLAYER_DEFINITION,
        )

        self._assert_say_inline_optional(TEND_TO_PLAYER_DEFINITION)

    def test_wait_definition_say_inline_optional_included(self) -> None:
        """wait definition に say_inline が optional で含まれる。"""
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            WAIT_DEFINITION,
        )

        self._assert_say_inline_optional(WAIT_DEFINITION)

    def test_explore_definition_say_inline_optional_included(self) -> None:
        """explore definition に say_inline が optional で含まれる。"""
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            EXPLORE_DEFINITION,
        )

        self._assert_say_inline_optional(EXPLORE_DEFINITION)

    def test_default_description_no_longer_guides_to_dedicated_speech_turn(self) -> None:
        """say_inline の共通説明文から旧誘導を消し、行動同時発話の用途を示す。"""
        assert "立ち去り際" not in SAY_INLINE_DEFAULT_DESCRIPTION
        assert "付随発話" not in SAY_INLINE_DEFAULT_DESCRIPTION
        assert "長い speech" not in SAY_INLINE_DEFAULT_DESCRIPTION
        # 用途の案内は system prompt の【この世界の決まり】へ寄せた。全ツールの
        # schema に同じ段落を複製する代わりに、1 度だけ書いて指す形にしている。
        # ここには「何を書く引数か」と参照だけが残る。
        assert "一言" in SAY_INLINE_DEFAULT_DESCRIPTION
        assert "【この世界の決まり】" in SAY_INLINE_DEFAULT_DESCRIPTION

    def test_speech_definition_keeps_channel_description_and_adds_inline_priority(self) -> None:
        """speak は到達範囲説明を保ち、通常報告は say_inline 優先と説明する。"""
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            SPEECH_DEFINITION,
        )

        description = SPEECH_DEFINITION.description
        assert "- whisper:" in description
        assert "- say:" in description
        assert "- shout:" in description
        assert "このツールは発話だけに 1 手を使う" in description
        assert "say_inline に添える方が同じ時間で行動も進む" in description

    def test_say_inline_tool_coverage_is_explicit_for_all_spot_graph_tools(self) -> None:
        """spot_graph tool の say_inline 採否を一覧で固定し、追加時の判断漏れを防ぐ。"""
        from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
            get_spot_graph_specs,
        )

        expected_with_say_inline = {
            TOOL_NAME_SPOT_GRAPH_ATTACK,
            # 売買は「これを買っていくよ」と声を掛けながら行うのが自然で、
            # 同席者に取引が観測されることとも噛み合う。
            TOOL_NAME_SPOT_GRAPH_BUY_ITEM,
            TOOL_NAME_SPOT_GRAPH_SELL_ITEM,
            # 取引は「これでどう?」と声を掛けながら行うのが自然で、同席者に
            # 観測されることとも噛み合う。
            TOOL_NAME_SPOT_GRAPH_TRADE_OFFER,
            TOOL_NAME_SPOT_GRAPH_TRADE_ACCEPT,
            TOOL_NAME_SPOT_GRAPH_TRADE_DECLINE,
            # 板の前での売り買いも、声を掛けながら行うのが自然。値を下げた
            # ことを一言添えられると、値動きが場の会話に乗る。
            #
            # 読むだけの market_view にも添えられる。**読んだことは誰の観測にも
            # ならない**ので、板を見ていると他人に伝える道はこれしかない。
            TOOL_NAME_SPOT_GRAPH_MARKET_VIEW,
            TOOL_NAME_SPOT_GRAPH_MARKET_LIST_ITEM,
            TOOL_NAME_SPOT_GRAPH_MARKET_BUY,
            TOOL_NAME_SPOT_GRAPH_MARKET_REPRICE,
            TOOL_NAME_SPOT_GRAPH_MARKET_CANCEL,
            TOOL_NAME_SPOT_GRAPH_MARKET_BID,
            TOOL_NAME_SPOT_GRAPH_MARKET_SELL,
            TOOL_NAME_SPOT_GRAPH_DROP_ITEM,
            TOOL_NAME_SPOT_GRAPH_EXPLORE,
            TOOL_NAME_SPOT_GRAPH_GIVE_ITEM,
            TOOL_NAME_SPOT_GRAPH_INTERACT,
            TOOL_NAME_SPOT_GRAPH_PICKUP_ITEM,
            TOOL_NAME_SPOT_GRAPH_TEND_TO_PLAYER,
            TOOL_NAME_SPOT_GRAPH_TRAVEL_TO,
            TOOL_NAME_SPOT_GRAPH_USE_ITEM,
            TOOL_NAME_SPOT_GRAPH_WAIT,
        }
        expected_without_say_inline = {
            TOOL_NAME_SPEECH,
            TOOL_NAME_SPOT_GRAPH_LISTEN,
            TOOL_NAME_SPOT_GRAPH_REPORT_BODY,
            TOOL_NAME_SPOT_GRAPH_SET_SUB_LOCATION,
            TOOL_NAME_SPOT_GRAPH_VOTE,
        }
        definitions = [definition for definition, _ in get_spot_graph_specs()]
        all_tool_names = {definition.name for definition in definitions}
        actual_with_say_inline = {
            definition.name for definition in definitions if "say_inline" in definition.parameters["properties"]
        }
        actual_without_say_inline = all_tool_names - actual_with_say_inline

        assert actual_with_say_inline == expected_with_say_inline
        assert actual_without_say_inline == expected_without_say_inline
        assert expected_with_say_inline | expected_without_say_inline == all_tool_names
        assert expected_with_say_inline & expected_without_say_inline == set()
        # 件数は集合の assert と重複するが、**集合を書き換えたときに件数の
        # 変化が目に入る**ようにしてある。経済統合 Phase 1 で買いと売りが
        # 加わって 12。
        # 経済統合 Phase 2 で取引 3 つが加わって 15。
        # 経済統合 Phase 3 で市場 4 つが加わって 19、買い板 2 つで 21、
        # 板を読む market_view で 22。
        assert len(actual_with_say_inline) == 22
