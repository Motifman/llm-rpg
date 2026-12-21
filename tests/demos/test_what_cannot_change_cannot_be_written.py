"""変えられないと宣言した属性を書く効果を、起動時に落とす。

## なぜこの試験が要るか

#1219 で「その属性は変えられない」を宣言できるようにし、#1220 でそれを表示へ
出した。**ところが、書き換える効果はそのまま書けた。**

書けてしまう状態は、**宣言しないより悪い**。「変えられない」と読んで諦めた
行為が、別の宣言では成立する。世界の規則が場所によって違うことになる。

## 何を落とすか

本人の自由 state を書く効果は 2 つある (`acting_player_status.merge_state` の
呼び出し元を数えた)。

| effect | 書くもの |
|---|---|
| `CHANGE_PLAYER_STATE` | `parameters.state_updates` を merge |
| `RECORD_PLAYER_STATE_TICK` | `state[state_key] = 現在 tick` |

**`RECORD_PLAYER_STATE_TICK` を忘れない。** 書き込むのが tick の数値なので、
生業が数値で上書きされるという**分かりにくい壊れ方**をする。

## 何を落とさないか

- **`initial_state`** — 初期値は変更ではない。`mutable: false` は「途中で
  変わらない」であって「初めから無い」ではない
- **宣言の無い属性** — 従来どおり書ける。新しい規則を既定にしない
- **`mutable: true`** — 変えられると宣言してあるので書ける
"""

from __future__ import annotations

import pytest

from ai_rpg_world.infrastructure.scenario.load_error import ScenarioLoadError


class TestABugInTheCodeIsNotBlamedOnTheScenario:
    """コードのバグを、シナリオの誤りとして報告しない。"""

    def test_an_unexpected_error_keeps_its_type(self) -> None:
        """読み込み以外の例外は、位置を足されずそのまま抜ける。

        位置を足す処理が `Exception` を広く捕まえると、`KeyError` のような
        **コードのバグが「あなたのシナリオが間違っています」に化ける**。
        静かな失敗より厄介で、**嘘の診断が付いた騒がしい失敗**は読んだ人を
        シナリオの方へ何時間も歩かせる。
        """
        from ai_rpg_world.infrastructure.scenario.declaration_site import declaring

        with pytest.raises(KeyError):
            with declaring("spot 'x' の"):
                raise KeyError("コードのバグ")

    def test_a_load_error_keeps_its_type(self) -> None:
        """読み込みエラーの型は、投げ直しても変わらない。

        型が変わると、それを名指しで捕まえている既存の検査が黙って外れる。
        """
        from ai_rpg_world.infrastructure.scenario.declaration_site import declaring

        with pytest.raises(ScenarioLoadError) as caught:
            with declaring("spot 'x' の"):
                raise ScenarioLoadError("元の理由")

        assert type(caught.value) is ScenarioLoadError
        assert "元の理由" in str(caught.value)
        assert "spot 'x' の" in str(caught.value)
