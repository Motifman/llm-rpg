"""会議の始まりの理由と終わりの理由の語彙が重ならないことを保証する。"""

from __future__ import annotations

from ai_rpg_world.domain.world_graph.enum.meeting_trigger import (
    MeetingEndReason,
    MeetingStartTrigger,
)


class TestTheVocabularyIsDeclaredOnce:
    """理由の語彙が 1 か所で宣言されている。"""

    def test_the_two_vocabularies_do_not_overlap(self) -> None:
        """始まりの理由と終わりの理由が重なっていない。

        重なると、どちらの表を引くべきかが理由だけでは決まらない。
        """
        start = {t.value for t in MeetingStartTrigger}
        end = {r.value for r in MeetingEndReason}

        assert start & end == set(), start & end
