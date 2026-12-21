"""互いを知らない 2 つの班に、会う前の相手の結果の告知と、声が届いた人数から、名前も存在も届かないことを保証する (#1531)。"""

from __future__ import annotations

from types import SimpleNamespace

# circular import 回避 (= Phase 9-4c test と同じ順序)
from ai_rpg_world.application.llm.services.action_result_store import (  # noqa: F401
    DefaultActionResultStore,
)
from ai_rpg_world.application.llm.services.world_llm_turn.speech_handler import (
    build_audience_summary,
)
from ai_rpg_world.application.speech.services.speech_audience_resolver import (
    SpeechAudienceMember,
)
from ai_rpg_world.domain.player.enum.player_enum import SpeechChannel
from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.domain.world_graph.enum.sound_clarity import SoundClarityEnum


class _Resolver:
    def __init__(self, members: list[SpeechAudienceMember]) -> None:
        self._members = members

    def resolve_audience_with_clarity(self, **_kwargs) -> list[SpeechAudienceMember]:
        return list(self._members)


def _clear(pid: PlayerId) -> SpeechAudienceMember:
    return SpeechAudienceMember(player_id=pid, clarity=SoundClarityEnum.CLEAR)


class TestAudienceCount:
    """話した本人に返る人数が、本人の知っている聞き手だけを数えることを保証する。"""

    def test_runtime_without_acquaintances_counts_everyone(self) -> None:
        """知り合いの記録を持たない runtime では、これまでどおり聞いた全員を数える。"""
        wiring = SimpleNamespace(
            runtime=SimpleNamespace(),
            speech_audience_resolver=_Resolver([_clear(PlayerId(2)), _clear(PlayerId(3))]),
        )

        assert build_audience_summary(wiring, PlayerId(1), SpeechChannel.SAY, None) == "（2 名に届いた）"
