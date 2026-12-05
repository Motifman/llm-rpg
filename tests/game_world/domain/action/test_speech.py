from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.action.action_outcome_for_actor import NothingNoticed
from ai_rpg_world.game_world.domain.action.speech import OrdinaryVoice, Shout, SpeechContent, Whisper
from ai_rpg_world.game_world.domain.action.unfound_listener import ListenerGone
from ai_rpg_world.game_world.domain.exception.action_exception import ListenerCannotBeLeftOutException
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception import NoTarget, NotWhispered, Voice
from ai_rpg_world.game_world.domain.perception.sound_stimulus import NameInWords
from ai_rpg_world.game_world.domain.value_object import PersonId

_GEN, _HARU = PersonId("gen"), PersonId("haru")
_LEARNED = TextWithUnassignedPeople("{person}は、{name}というらしい。")


class TestAloudReachTowardUnfoundListener:
    """ふつうの声と叫ぶが、選べなかった相手を to から外して話す決まりを保証する (#2406)。"""

    @pytest.mark.parametrize("reach", [OrdinaryVoice(), Shout()], ids=["ordinary_voice", "shout"])
    def test_the_voice_does_not_call_the_listener_left_out_by_name(self, reach: OrdinaryVoice | Shout) -> None:
        """去ったゲンを外したハルの声は、言葉にゲンの名前があってもゲンの名前を明かさず、話し手ハル自身の名前だけを見る。"""
        left_out = reach.toward_unfound(ListenerGone(_GEN))

        assert left_out.voice_saying(_HARU, SpeechContent("ゲン、待って"), _LEARNED) == Voice(
            NotWhispered(), (NameInWords(_HARU, "ゲン、待って", _LEARNED),)
        )

    @pytest.mark.parametrize("reach", [OrdinaryVoice(_GEN), Shout(_GEN)], ids=["ordinary_voice", "shout"])
    def test_the_listener_left_out_is_no_one_spoken_to(self, reach: OrdinaryVoice | Shout) -> None:
        """to を外した声は誰にも向けない声になり、聞き手の文も「…に向かって」の無い文を選ぶ。"""
        left_out = reach.toward_unfound(ListenerGone(_GEN))

        assert left_out.listener() == NoTarget()
        assert not left_out.calls_someone()
        assert left_out.copresence_requirements() == ()

    def test_a_voice_toward_someone_present_tells_the_speaker_nothing_more(self) -> None:
        """相手を外さなかった声は、話し手に理由を伝えない。"""
        assert OrdinaryVoice(_GEN).noticed_by_speaker() == NothingNoticed()
        assert OrdinaryVoice().noticed_by_speaker() == NothingNoticed()


class TestWhisperTowardUnfoundListener:
    """ささやきは相手を外して話せないことを保証する (#2406)。"""

    def test_a_whisper_cannot_leave_its_listener_out(self) -> None:
        """ささやきに選べなかった相手を渡すと、ListenerCannotBeLeftOutException を投げる。"""
        with pytest.raises(ListenerCannotBeLeftOutException):
            Whisper(_GEN).toward_unfound(ListenerGone(_GEN))
