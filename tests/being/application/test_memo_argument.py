from __future__ import annotations

from ai_rpg_world.being.application.memo_argument import memo_field_property


def _sources(**offered: bool) -> list[str]:
    return memo_field_property(**offered)["items"]["properties"]["source"]["enum"]  # type: ignore[no-any-return]


class TestMemoFieldProperty:
    """memo_field_property が、宣言に応じて出どころの選択肢を出し分けることを保証する。"""

    def test_known_is_offered_only_when_declared(self) -> None:
        """「前から知っていた」(known) は宣言があるときだけ選択肢に入り、説明が from を書かないことに触れる。宣言が無い古い世界の選択肢は変わらない (#2377)。"""
        assert _sources(episode_source_offered=True) == ["self", "heard", "episode"]
        assert _sources(episode_source_offered=True, known_source_offered=True) == ["self", "heard", "known", "episode"]
        description = memo_field_property(episode_source_offered=True, known_source_offered=True)["description"]
        assert "known = 前から知っていた" in description
        assert "前から知っていたことは episode ではなく known にする。" in description

    def test_description_states_the_limits_of_each_kind(self) -> None:
        """引数の説明に、件数の上限 (やること 5 件・分かったこと 20 件・人について 5 件) を書く (#2403)。"""
        description = memo_field_property(episode_source_offered=False)["description"]

        assert "件数の上限は やること 5 件・分かったこと 20 件・人について 5 件 で" in description
