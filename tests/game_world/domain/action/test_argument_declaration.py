from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.action.argument_declaration import ItemArgument, TextArgument
from ai_rpg_world.game_world.domain.exception.action_argument_exception import (
    ArgumentWritesBreaksCandidateRowException,
)
from ai_rpg_world.game_world.domain.value_object import DisplayName


class TestWhatAnArgumentAsksToWrite:
    """TextArgument と ItemArgument が、【選べる操作】の行で括弧に入れて出す「何を書くか」に、行の括弧を閉じ違える文字を持たせないことを保証する (#2476)。"""

    @pytest.mark.parametrize("kind", [TextArgument, ItemArgument])
    @pytest.mark.parametrize("bracket", ["(", ")"])
    def test_ascii_bracket_in_what_to_write_is_refused(self, kind: type, bracket: str) -> None:
        """何を書くかに半角の「(」か「)」があると、ArgumentWritesBreaksCandidateRowException を投げ、その文字と文を伝える。"""
        writes = f"一番目{bracket}古い語{bracket}"

        with pytest.raises(ArgumentWritesBreaksCandidateRowException) as raised:
            kind(writes=DisplayName(writes))

        assert repr(bracket) in str(raised.value) and writes in str(raised.value)

    @pytest.mark.parametrize("kind", [TextArgument, ItemArgument])
    @pytest.mark.parametrize(
        "written", ["一番目（古い語）", '"断片語"', "語, 二つ", "語、二つ", "語: 一つ", "「断片語」"]
    )
    def test_characters_the_row_still_reads_are_accepted(self, kind: type, written: str) -> None:
        """全角の括弧・「"」・「,」・「、」・「:」・「「」」は、行を壊さないので、何を書くかとしてそのまま持てる。"""
        assert kind(writes=DisplayName(written)).writes == DisplayName(written)
