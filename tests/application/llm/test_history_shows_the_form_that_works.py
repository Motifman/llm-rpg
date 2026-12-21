"""履歴には、次に真似しても通る形の引数だけが残る。

## なぜ

resolver は崩れた表記 (``"祭壇"`` のような quote つき) を救って成功させる。
ところが履歴 (直近の出来事) には LLM が送った生値がそのまま積まれていたので、
**「その書き方で通った」と読めてしまい、崩れが定着していた**。供物競争 run で
実際に、quote つきの ``destination_label`` が成功例として履歴に並び、以降ずっと
同じ形で送られ続けた。

同じ run で ``action_name`` は quote 救済が実装されておらず (ツール定義は
target_label 側で「quote ごとでも解釈する」と約束していたのに) 、表示どおりに
``"offer_wheat"`` と渡した手番が失敗していた。

本ファイルは 2 つを対で守る。**救って成功させる**ことと、**成功した形だけを
履歴に残す**ことは、どちらか片方だけでは崩れを増やす。
"""

from __future__ import annotations

from typing import Any, ClassVar

import pytest

from ai_rpg_world.application.llm.services._argument_resolvers.spot_graph_resolver import (
    canonical_identifiers,
    normalize_action_name_candidates,
)
from ai_rpg_world.application.llm.services.action_summary_format import (
    project_action_arguments_for_history,
)


class TestBrokenActionNamesAreRecognized:
    """表示を写したときの表記の崩れから、実在する操作名の候補を取り出せる。"""

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ('"offer_wheat"', "offer_wheat"),
            ("'offer_wheat'", "offer_wheat"),
            ('麦を刈る → "reap_wheat"', "reap_wheat"),
            ("麦を刈る → reap_wheat", "reap_wheat"),
        ],
    )
    def test_the_intended_name_is_among_the_candidates(self, raw: str, expected: str) -> None:
        """quote つき・表示行の丸ごとコピーから、操作名が候補に現れる。"""
        assert expected in normalize_action_name_candidates(raw)

    def test_a_clean_name_stays_first(self) -> None:
        """崩れていない名前は、そのまま先頭候補になる (**正の対照**)。"""
        assert normalize_action_name_candidates("offer_wheat")[0] == "offer_wheat"

    def test_an_invented_name_gains_nothing(self) -> None:
        """存在しない名前を発明しても、候補は増えない。

        65 run で 111 件あった「表示に無い操作の発明」は救わない — 救うと
        「適当に書いても通る」を教えることになる。
        """
        assert normalize_action_name_candidates("check_gold") == ["check_gold"]


class TestTheHistoryKeepsTheCanonicalForm:
    """履歴の識別引数は、解決に使った正規値に置き換わる。"""

    def test_a_canonical_value_replaces_the_raw_one(self) -> None:
        """崩れた生値ではなく、正規値が履歴に残る。"""
        identifiers, _ = project_action_arguments_for_history(
            {"destination_label": '"祭りの広場"', "inner_thought": "行くか"},
            canonical_identifiers={"destination_label": "祭りの広場"},
        )

        assert identifiers["destination_label"] == "祭りの広場"

    def test_without_canonical_the_raw_value_is_kept(self) -> None:
        """正規値が無ければ従来どおり生値を残す (**後方互換**)。

        救済の対象でない引数まで黙って書き換えない。
        """
        identifiers, _ = project_action_arguments_for_history({"destination_label": "祭りの広場"})

        assert identifiers["destination_label"] == "祭りの広場"

    def test_free_text_is_still_only_named(self) -> None:
        """自由文は従来どおり名前だけ残る (正規値の導入で壊れていない)。"""
        identifiers, free_text = project_action_arguments_for_history(
            {"content": "やあ", "destination_label": "広場"},
            canonical_identifiers={"destination_label": "広場"},
        )

        assert "content" not in identifiers
        assert free_text == ("content",)


class TestCollectingTheCanonicalValue:
    """正規値は、生値と違うものだけを集める。raw args は変更しない。"""

    def test_a_difference_is_collected(self) -> None:
        args: dict[str, Any] = {"destination_label": '"広場"'}

        assert canonical_identifiers(args, destination_label="広場") == {"destination_label": "広場"}

    def test_no_difference_collects_nothing(self) -> None:
        """生値と同じなら集めない (無駄な差分を作らない)。"""
        args: dict[str, Any] = {"destination_label": "広場"}

        assert canonical_identifiers(args, destination_label="広場") == {}

    def test_the_raw_arguments_are_left_untouched(self) -> None:
        """入力 dict を書き換えない。

        raw args は fingerprint と行動要約のフォールバック表示にも使われる。
        内部キーを混ぜると、そちらへ漏れる。
        """
        args: dict[str, Any] = {"destination_label": '"広場"'}

        canonical_identifiers(args, destination_label="広場")

        assert args == {"destination_label": '"広場"'}


class TestWhichIdentifiersAreNormalizedSoFar:
    """正規化済みの識別引数を表で持ち、抜けを見えるようにする。

    識別引数 (IDENTIFIER_STRING) は 12 種類ある。resolver が救済しても
    正規値を報告しなければ履歴には崩れが残るので、**どこまで塞いだかを
    表にして、残りが見えない状態にしない**。増やしたらこの表に足す。
    """

    #: (引数名, 正規値を報告する resolver がある)
    _COVERAGE: ClassVar[dict[str, bool]] = {
        "destination_label": True,  # travel_to
        "target_label": True,  # interact
        "action_name": True,  # interact
        "item_label": True,  # use_item / drop_item
        "ground_item_label": False,  # pickup_item
        "merchant_label": False,  # buy_item / sell_item
        "offerer_player_label": False,  # trade_accept / decline
        "sub_location_label": False,  # set_sub_location
        "channel": False,  # speak (resolver を通らない)
        "handle": False,  # memory_*
    }

    def test_the_table_only_names_real_identifier_arguments(self) -> None:
        """表の名前が、実在する識別引数の分類と一致する。

        名前を間違えると表が空振りする (実在しない引数は誰も報告しない
        ので、False のまま永久に緑)。
        """
        from ai_rpg_world.application.llm.contracts.action_argument_classification import (
            ACTION_ARGUMENT_CLASSIFICATIONS,
            ActionArgumentDisplayKind,
        )

        identifiers = {
            name
            for name, kind in ACTION_ARGUMENT_CLASSIFICATIONS.items()
            if kind is ActionArgumentDisplayKind.IDENTIFIER_STRING
        }

        assert set(self._COVERAGE) <= identifiers, f"表に実在しない引数がある: {set(self._COVERAGE) - identifiers}"

    def test_the_covered_ones_are_actually_covered(self) -> None:
        """True と書いた引数は、resolver が本当に正規値を報告している。"""
        import inspect

        from ai_rpg_world.application.llm.services._argument_resolvers import (
            spot_graph_resolver,
        )

        source = inspect.getsource(spot_graph_resolver)
        for name, covered in self._COVERAGE.items():
            if covered:
                assert f"{name}=" in source, f"{name} は正規化済みのはずだが canonical_identifiers に無い"
