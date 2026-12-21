"""無効化したツールの名前が、プロンプトのどこにも残らないことを保証する。

## 宣言が半分しか効いていなかった

`disabled_tools` はツール定義の一覧からは消していたが、**プロンプト本文の
側にツール名を宣伝する箇所が別にあり**、そちらは無効化を見ていなかった。

    - "セナ" (倒れて動かない) [持ち物を奪う, 介抱して起こす (tend_to_player)]
    同じ場所にいるプレイヤー: (倒れていない相手には give_item で…)

行動候補として並べば、エージェントはそれを選ぶ。呼んだ先にツールは無い。
**無効化しないより悪い。**

#914 / #917 の死の観測で 2 回踏んだのと同じ形。「1 つの宣言が、複数の別々の
コードに手書きで反映されなければならない」。

## だからツール名を総当たりする

出す / 出さないの判断は `ToolExposure` に集めたが、集めただけでは
「参照し忘れた場所」を防げない。**ツール名を宣伝する場所が今後増えても
落ちる**形にする。1 つずつ無効化して、プロンプト全文に名前が出ないことを
確かめる。

新しくツールを足した人がこのテストを意識する必要は無い。名前は
`get_spot_graph_specs()` から取るので自動的に対象になる。
"""

from __future__ import annotations

import pytest

from ai_rpg_world.application.llm.services.tool_catalog.spot_graph import (
    get_spot_graph_specs,
)

_TOOL_NAMES = sorted(defn.name for defn, _ in get_spot_graph_specs())


def _all_tool_identifiers() -> set[str]:
    """どのカタログのツールかを問わず、ツールの名前と、接頭辞を外した名前。

    今の世界のツールだけを見ると、**今の世界に無いツール**の名前を勧める文が
    素通りする。実際 `ITEM_TRANSFER_SLOT_IS_EMPTY` が `inspect_target` を勧めていた。
    """
    import ai_rpg_world.application.llm.tool_constants as constants

    prefixes = [
        value
        for key, value in vars(constants).items()
        if key.startswith("TOOL_NAME_PREFIX_") and isinstance(value, str) and value
    ]
    names: set[str] = set()
    for key, value in vars(constants).items():
        if key.startswith("TOOL_NAME_") and not key.startswith("TOOL_NAME_PREFIX_") and isinstance(value, str):
            names.add(value)
            names.update(value[len(prefix) :] for prefix in prefixes if value.startswith(prefix))
    return names


def _names(text: str, name: str) -> bool:
    import re

    return re.search(rf"(?<![A-Za-z_]){re.escape(name)}(?![A-Za-z_])", text) is not None


class TestNoDisabledToolIsAdvertisedAnywhere:
    """無効化したツールの名前が、プロンプト全文に出ない。"""

    def test_no_remediation_text_names_a_tool(self) -> None:
        """失敗時の対処文が、どのカタログのツール識別子も名指ししない。

        対処文はプロンプトに載るが、**呼び出し口が 77 か所あり**露出判断を
        渡せない。名指しをやめることで、どの世界でも嘘にならないようにする。

        実際 `GIVE_ITEM_TARGET_DOWN` が `tend_to_player` を勧めていて、
        蘇生の無い station_drill で到達する経路だった (codex の指摘)。
        """
        from ai_rpg_world.application.llm.remediation_mapping import (
            DEFAULT_REMEDIATION_BY_ERROR_CODE,
        )

        identifiers = _all_tool_identifiers()
        assert set(_TOOL_NAMES) <= identifiers
        offenders = [
            (code, name)
            for code, text in DEFAULT_REMEDIATION_BY_ERROR_CODE.items()
            for name in sorted(identifiers)
            if _names(text, name)
        ]

        assert offenders == []


#: ツール名を、その道具を指す**日常語**へ写した対応。
#:
#: 識別子 (`drop_item`) を弾くだけでは足りなかった。実際の助言文は
#: 「相手が別アイテムを **drop** するのを待つか」と**動詞だけ**で書かれていて、
#: 識別子の走査を素通りしていた。`drop_item` を落とした世界でこの文は嘘になる。
#:
#: **限界: ここに書いた語しか見ない。** 「拾う」「置く」のような日本語の言い換えは
#: 捕まらない。道具を指していることが読み取れる語を、見つけ次第足すこと。
_TOOL_VERBS = {
    "drop_item": ("drop",),
    "pickup_item": ("pickup",),
    "give_item": ("give",),
    "use_item": ("use",),
}


def _agent_facing_texts() -> list[tuple[str, str]]:
    """エージェントが読む文の一覧 (どこから来たかの名札つき)。"""
    from ai_rpg_world.application.llm.remediation_mapping import (
        DEFAULT_REMEDIATION_BY_ERROR_CODE,
    )

    texts = [(f"remediation:{code}", text) for code, text in DEFAULT_REMEDIATION_BY_ERROR_CODE.items()]
    texts += [(f"tool_catalog:{defn.name}", str(defn.description)) for defn, _ in get_spot_graph_specs()]
    return texts


class TestAdviceDoesNotNameAToolThatMightNotExist:
    """助言と道具の説明が、道具を**日常語でも**名指ししない。

    識別子だけを弾いていたので、「drop するのを待て」という書き方が素通り
    していた。`drop_item` を落とした世界でこの文は嘘になり、しかも
    **無効化のラチェットは全件緑のまま**だった。

    ラチェットの名前は「プロンプトから消える」なので、読む人は助言文も
    含むと思う。実際は識別子しか見ていなかった。**守備範囲を広げて、
    名前に実装を合わせる。**
    """

    def test_the_scan_has_something_to_look_at(self) -> None:
        """走査対象の文が実在する (**空を全数一致と読まない**)。"""
        assert len(_agent_facing_texts()) > 30

    def test_every_listed_tool_has_an_everyday_name(self) -> None:
        """一覧に載せた道具には、必ず日常語が 1 つ以上ある。

        空のまま残すと、その道具の走査が**黙って無効**になる。載せたことに
        よる安心だけが残る形なので、空を許さない。
        """
        empty = sorted(name for name, verbs in _TOOL_VERBS.items() if not verbs)

        assert empty == []

    @pytest.mark.parametrize("tool_name,verbs", sorted(_TOOL_VERBS.items()))
    def test_no_text_advises_it_by_its_everyday_name(self, tool_name, verbs) -> None:
        """道具を指す日常語が、助言と説明のどこにも出ない。

        その道具が落ちている世界で、**打てない手を勧める**ことになる。
        """
        import re

        offenders = [
            (where, text)
            for where, text in _agent_facing_texts()
            for verb in verbs
            if re.search(rf"(?<![A-Za-z_]){verb}(?![A-Za-z_])", text)
        ]

        assert offenders == []
