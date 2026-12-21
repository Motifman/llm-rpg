"""会議中のプロンプトが、その場で選べるものだけを見せることを保証する。

## 何が起きていたか

実 run 009 で、会議中のプロンプトが探索中と**まったく同じ**だった。

    接続先: 集会室の扉 → "集会室"（通行可）      ← 会議中は移動できない
    オブジェクト: "配線箱" …                     ← 会議中は触れない
    同じ場所にいるプレイヤー: (give_item で渡せる) ← 会議中は渡せない

「選べるのに必ず失敗する手」を並べない (#860) に真正面から反していた。
実際アオイは会議の最中に棚卸しを進めようとし、思考にも「話し合い中だけど、
私の担当の棚卸しをまず進めたい」と出ていた。

## 判断は 1 か所に置く

各ビルダの中で ``is_meeting`` を見る形は採らない。**今日 2 回踏んだ
「判断が散る」形そのもの**だから (死の観測 / ツールの出し分け)。
``prompt_section_layout`` の表に集める。

## 空間の知識は失わない

Among Us では会議中も地図を見られる。**消えるのは操作であって、空間の
知識ではない。** 見取り図はシステムプロンプトにあるので (#949)、接続先を
落としても推論の材料は残る。
"""

from __future__ import annotations


class TestEveryEnumValueHasAName:
    """表示辞書が、対応する enum の全件を持っている。

    ## なぜ要るか

    明るさの呼び名を共有定数に出したとき、**表と enum の対応を縛らなかった**。

    - ``LightingEnum`` は 4 件なのに表は 3 件で、``PITCH_BLACK`` だけ生値が
      出た。しかも夜 + 嵐の屋外で実際に到達する。**この仕組みが消しに来た
      生値が、一番暗いときにだけ残っていた**
    - ``気温: WARM`` は 2 行下にあったのに手つかずだった
    - 天候の呼び名が関数の中で組み立てられ、別モジュールにも同じ表があった

    どれも「表を作ったが、抜けを検出する仕組みが無い」1 つの形 (claude の
    指摘)。``PromptSection`` / ``GamePhase`` に付けたのと同じ網羅をここにも
    付ける。

    **特定の値を列挙して「無いこと」を見る形では駄目。** 元のテストは
    ``("BRIGHT", "DARK", "DIM")`` の 3 つしか見ておらず、PITCH_BLACK を
    素通りさせていた。enum 側から引く。
    """

    def test_no_value_is_missing_from_its_table(self) -> None:
        """どの enum 値にも呼び名がある。"""
        from ai_rpg_world.application.llm.services.world_vocabulary import (
            DISPLAY_TABLES,
        )

        for enum_cls, table in DISPLAY_TABLES:
            missing = [e.value for e in enum_cls if e.value not in table]
            assert missing == [], (enum_cls.__name__, missing)

    def test_no_table_has_a_stale_key(self) -> None:
        """表に、enum から消えたキーが残っていない。

        残っていても害は無いが、**消えた概念の呼び名が残っている**のは
        読み手を惑わせる。
        """
        from ai_rpg_world.application.llm.services.world_vocabulary import (
            DISPLAY_TABLES,
        )

        for enum_cls, table in DISPLAY_TABLES:
            known = {e.value for e in enum_cls}
            assert set(table) <= known, (enum_cls.__name__, set(table) - known)

    def test_an_unknown_value_does_not_leak(self) -> None:
        """表に無い値は、生値ではなく空を返す。

        生値を返すと「載せ忘れた」ことが誰にも見えないまま漏れ続ける。
        **行が薄くなるほうが、enum が出るよりまし。**
        """
        from ai_rpg_world.application.llm.services.world_vocabulary import (
            lighting_display,
        )

        assert lighting_display("SOMETHING_NEW") == ""
