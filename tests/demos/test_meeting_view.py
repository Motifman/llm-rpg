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

import pytest

from ai_rpg_world.application.llm.services.prompt_section_layout import (
    INTENTIONALLY_UNUSED,
    SECTIONS_BY_PHASE,
    PromptSection,
    sections_for,
)
from ai_rpg_world.domain.world_graph.enum.game_phase import GamePhase


class TestEveryPhaseAndSectionIsAccountedFor:
    """フェーズと節の割り当てに漏れが無い。"""

    def test_every_phase_has_a_layout(self) -> None:
        """全 GamePhase が表に載っている。

        **真偽値で引くと、フェーズが 3 つ目になったときに黙って自由時間へ
        縮退する** (codex の指摘)。新しいフェーズで使えない対象が並び続ける
        ことに誰も気づけない。
        """
        for phase in GamePhase:
            assert phase in SECTIONS_BY_PHASE, phase

    def test_an_unknown_phase_raises(self) -> None:
        """知らないフェーズは例外になる。"""
        with pytest.raises(KeyError):
            sections_for("MEETING")  # type: ignore[arg-type]

    def test_every_section_is_used_somewhere(self) -> None:
        """どの節も、どこかのフェーズに割り当てられている。

        表から漏れた節は**黙って消える**。意図して外すなら
        `INTENTIONALLY_UNUSED` に理由つきで書く。
        """
        assigned = {s for sections in SECTIONS_BY_PHASE.values() for s in sections}

        for section in PromptSection:
            assert section in assigned or section in INTENTIONALLY_UNUSED, section

    def test_free_roam_keeps_its_original_order(self) -> None:
        """自由時間の並びが従来どおり。

        **プレフィックスキャッシュを守るため** (codex の指摘)。順序が変わると
        過去 run とのプロンプト比較も崩れる。

        経済統合 Phase 3 で MARKET_BOARD を MERCHANTS の直後に足した。どちらも
        「いくらで買えるか」を読む節で、所持金と突き合わせる判断も同じ。
        会議中は市場ツールが出ないので、こちらも会議の並びからは落とす。

        経済統合 Phase 2 で TRADE_OFFERS を GOLD の直後に足した。会議中は
        落とす (取引ツールも会議中は出ないので、節だけ残すと「見えるのに手が
        無い」状態になる)。

        経済統合 Phase 1 で MERCHANTS と GOLD を MONSTERS と INVENTORY の間へ
        足した。**従来の 10 節の相対順は 1 つも動かしていない**。新しい 2 節は
        商人を宣言した世界でしか行を出さないので、宣言の無い既存シナリオの
        本文は 1 文字も変わらない (実際の run での確認は
        tests/demos/test_declared_economy_reaches_the_prompt.py が持つ)。
        """
        assert sections_for(GamePhase.FREE_ROAM) == (
            PromptSection.CONNECTIONS,
            PromptSection.OBJECTS,
            PromptSection.SUB_LOCATIONS,
            PromptSection.ENTITIES_WITH_ACTIONS,
            PromptSection.MONSTERS,
            PromptSection.MERCHANTS,
            PromptSection.MARKET_BOARD,
            PromptSection.GOLD,
            PromptSection.TRADE_OFFERS,
            PromptSection.INVENTORY,
            PromptSection.GROUND_ITEMS,
            PromptSection.NEEDS,
            PromptSection.ACTIVE_EFFECTS,
            PromptSection.AGENT_STATUS,
        )


class TestEngineWordsAreGone:
    """engine の語彙がプロンプトに出ない (#892)。"""

    def test_undeclared_state_is_still_shown(self) -> None:
        """呼び名の宣言が無い state は今までどおり出る。

        一度は落とす実装にしたが、それだと `cursed=true` のような自由 state
        を持つ世界で節が丸ごと消えた。**毒や呪いは本人が自己認識するための
        情報**で、消してよいものではない。
        """
        from ai_rpg_world.application.llm.services.spot_graph_current_state_formatter import (  # noqa: E501
            _render_own_state,
        )

        assert _render_own_state({"cursed": True}, {}) == ["cursed=true"]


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
