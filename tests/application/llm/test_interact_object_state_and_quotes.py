"""interact / attack / whisper / tend_to_player / set_sub_location の
UI 可視性を向上させる (Y_after_pr639_640_200tick 後続、PR-EE + PR-FF + PR-X)。

Y_after_pr639_640 の分析で以下の 3 問題が判明:

1. **object 状態が prompt に露出しない (PR-X)**: `SpotGraphObjectEntry.state`
   は domain / DTO に存在するが、``_build_object_section`` が表示していない。
   結果 LLM は「もう漁り尽くした」茂み / 流木の山 に何度も gather を
   発火し PRECONDITION_FAILED を量産する (実測 13 件)。

2. **action 表示が冗長 (PR-EE)**: 現状 ``[gather(action_name="gather")]``
   のように「表示名 + action_name」の 2 重表記。LLM は action_name の
   quote 内をコピーする振る舞いが観察されるが、冗長で認知負荷が高い。
   ``[gather, examine]`` に簡略化する。

3. **quote 規約が object / player / monster / sub_location に未適用
   (PR-FF)**: PR #639/#640 で travel_to / use_item / drop_item など 6 tool
   に「``""`` 内が渡すべき値」規約を導入したが、残り 4 section (object
   / player / monster / sub_location) が quote されていない。全 tool
   横断規約に揃える。

3 変更をまとめて 1 PR にする理由: 同じ section を触るので cache 検証も
1 回で済む。動的セクション (object の state 変動を含む) だが、既存の
current_state セクション内で recent_events より上位ではないので cache
影響は限定的。
"""

from __future__ import annotations

from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
    INTERACT_DEFINITION,
)


class TestSubLocationResolverStripsQuotes:
    """set_sub_location resolver が quote 込み入力を解決できる (regression:
    code-review CRITICAL、prompt 表示が ``"祭壇前"`` になったので resolver も
    quote strip を通す必要がある)。"""

    def test_quote_per_sub_location_resolve(self) -> None:
        """LLM が prompt 表示通り ``sub_location_label='"祭壇前"'`` と渡して
        きても解決できる。他 4 resolver (object/player/attack/tend) と同じく
        ``_normalize_label_candidates`` 経由で quote が剥がれる。"""
        from ai_rpg_world.application.llm.contracts.dtos import (
            ToolRuntimeContextDto,
            ToolRuntimeTargetDto,
        )
        from ai_rpg_world.application.llm.services._argument_resolvers.spot_graph_resolver import (
            resolve_sub_location_target,
        )

        ctx = ToolRuntimeContextDto(
            current_spot_id=1,
            current_sub_location_id=None,
            targets={
                "SL1": ToolRuntimeTargetDto(
                    label="SL1",
                    kind="spot_graph_sub_location",
                    display_name="祭壇前",
                    sub_location_id=42,
                ),
            },
        )
        # quote ごと渡す
        target = resolve_sub_location_target('"祭壇前"', ctx)
        assert target is not None
        assert target.sub_location_id == 42

    def test_quote_resolve(self) -> None:
        """後方互換: quote なし入力もこれまで通り動く。"""
        from ai_rpg_world.application.llm.contracts.dtos import (
            ToolRuntimeContextDto,
            ToolRuntimeTargetDto,
        )
        from ai_rpg_world.application.llm.services._argument_resolvers.spot_graph_resolver import (
            resolve_sub_location_target,
        )

        ctx = ToolRuntimeContextDto(
            current_spot_id=1,
            current_sub_location_id=None,
            targets={
                "SL1": ToolRuntimeTargetDto(
                    label="SL1",
                    kind="spot_graph_sub_location",
                    display_name="祭壇前",
                    sub_location_id=42,
                ),
            },
        )
        target = resolve_sub_location_target("祭壇前", ctx)
        assert target is not None
        assert target.sub_location_id == 42


class TestInteractDescriptionMentionsQuoteRegime:
    """INTERACT_DEFINITION の target_label description が quote 規約に触れる。"""

    def test_target_label_description_included(self) -> None:
        """objectlabeldescription にクオート規約が含まれる。"""
        desc = INTERACT_DEFINITION.parameters["properties"]["target_label"]["description"]
        assert '"' in desc
        assert "囲ま" in desc or "クオート" in desc or "ダブルクォート" in desc

    def test_description_string(self) -> None:
        """description は静的文字列。"""
        desc = INTERACT_DEFINITION.parameters["properties"]["target_label"]["description"]
        assert isinstance(desc, str)
        assert "{" not in desc
