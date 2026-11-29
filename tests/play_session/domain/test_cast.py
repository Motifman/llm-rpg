from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.being.contract import Description, EnvironmentEntry, Introduction, Orientation
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId
from ai_rpg_world.play_session.domain.cast import BeingCastInWorldEvent, Cast, Casting, CastMember, NameLearnedByBeing
from ai_rpg_world.play_session.domain.play_session_exception import (
    CastValidationException,
    PersonAlreadyBriefedException,
    PersonNotBriefedException,
    PersonNotCastException,
)
from tests.play_session.play_state_examples import ORIENTATION, briefed_cast

_WORLD = WorldId("mine#1")
_GEN, _SAYO, _HARU = PersonId("gen"), PersonId("sayo"), PersonId("haru")
_ORIENTATION = Orientation((Description(heading="この世界について", text="冬が近い廃村。"),))


def _cast() -> Cast:
    return Cast(
        _WORLD,
        "廃坑の山村",
        (
            CastMember(_GEN, BeingId("being_gen"), "ゲン"),
            CastMember(_SAYO, BeingId("being_sayo"), "サヨ"),
            CastMember(_HARU, BeingId("being_haru"), "ハル"),
        ),
    )


class TestCastMembers:
    """Cast が、登場人物と Being を 1 対 1 で結び、重なる配役を断ることを保証する。"""

    @pytest.mark.parametrize(
        ("environment_name", "members"),
        [("廃坑の山村", ()), (" ", (CastMember(_GEN, BeingId("being_gen"), "ゲン"),))],
        ids=["no_members", "blank_environment_name"],
    )
    def test_empty_cast_or_blank_environment_name_is_refused(
        self, environment_name: str, members: tuple[CastMember, ...]
    ) -> None:
        """配役が 1 人もいないか、環境の名前が空白だけなら CastValidationException で断る。"""
        with pytest.raises(CastValidationException):
            Cast(_WORLD, environment_name, members)

    @pytest.mark.parametrize(
        "second",
        [
            CastMember(_GEN, BeingId("being_other"), "ゲンジ"),
            CastMember(PersonId("other"), BeingId("being_gen"), "ゲンジ"),
            CastMember(PersonId("other"), BeingId("being_other"), "ゲン"),
        ],
        ids=["same_person", "same_being", "same_name"],
    )
    def test_repeated_person_being_or_name_is_refused(self, second: CastMember) -> None:
        """同じ登場人物・同じ Being・同じ名前が 2 回出ると CastValidationException で断る。紹介は名前で渡すので、名前の重なりも断る。"""
        with pytest.raises(CastValidationException):
            Cast(_WORLD, "廃坑の山村", (CastMember(_GEN, BeingId("being_gen"), "ゲン"), second))

    def test_being_of_returns_the_being_playing_the_person(self) -> None:
        """ゲンを演じる Being は being_gen になり、配役に無いミオを聞くと PersonNotCastException で断る。"""
        cast = _cast()

        assert cast.being_of(_GEN) == BeingId("being_gen")
        with pytest.raises(PersonNotCastException):
            cast.being_of(PersonId("mio"))

    def test_name_learned_is_told_as_whose_being_learned_which_name_in_which_environment(self) -> None:
        """ハルがゲンの名前を知ると、知ったのは being_haru、名前はゲンの Being の名前「ゲン」、環境は「廃坑の山村」になる (#2384)。"""
        assert _cast().name_learned(knower=_HARU, known=_GEN) == NameLearnedByBeing(
            being_id=BeingId("being_haru"), environment_name="廃坑の山村", name="ゲン"
        )

    def test_person_not_cast_is_refused(self) -> None:
        """配役に無い登場人物に渡そうとすると PersonNotCastException で断る。"""
        with pytest.raises(PersonNotCastException):
            _cast().brief(PersonId("mio"), orientation=_ORIENTATION, imposed_goal="外へ出る。", known_people=())

    def test_people_lists_every_cast_person_in_cast_order(self) -> None:
        """ゲン・サヨ・ハルの順に配役すると、people はその 3 人をその順で返す。"""
        assert _cast().people() == (_GEN, _SAYO, _HARU)


class TestCastBrief:
    """Cast.brief が、知っている人を Being の名前の紹介にした取り決めを持ち、渡したことをドメインイベントで知らせることを保証する。"""

    def test_entry_introduces_known_people_by_their_being_names(self) -> None:
        """ゲンが知っている人をサヨとすると、取り決めは環境の名前・課す目的・サヨの紹介を持ち、ハルは紹介しない。"""
        cast = _cast()

        cast.brief(_GEN, orientation=_ORIENTATION, imposed_goal="外へ出る。", known_people=(_SAYO,))

        assert cast.entry_of(_GEN) == EnvironmentEntry(
            environment_name="廃坑の山村", imposed_goal="外へ出る。", introductions=(Introduction(name="サヨ"),)
        )
        assert cast.orientation_of(_GEN) == _ORIENTATION

    def test_brief_records_event_with_entry_and_orientation(self) -> None:
        """ゲンに渡すと、世界・登場人物・Being・取り決め・案内を持つ BeingCastInWorldEvent が 1 件たまる。"""
        cast = _cast()

        cast.brief(_GEN, orientation=_ORIENTATION, imposed_goal="外へ出る。", known_people=(_SAYO,))

        [event] = cast.get_events()
        assert isinstance(event, BeingCastInWorldEvent)
        assert (event.world, event.person, event.being_id, event.entry, event.orientation) == (
            _WORLD,
            _GEN,
            BeingId("being_gen"),
            cast.entry_of(_GEN),
            _ORIENTATION,
        )

    def test_known_person_not_cast_is_refused_without_briefing(self) -> None:
        """知っている人が配役に無いと PersonNotCastException で断り、ゲンには何も渡さず、イベントもためない。"""
        cast = _cast()

        with pytest.raises(PersonNotCastException):
            cast.brief(_GEN, orientation=_ORIENTATION, imposed_goal="外へ出る。", known_people=(PersonId("mio"),))

        assert cast.get_events() == []
        with pytest.raises(PersonNotBriefedException):
            cast.entry_of(_GEN)

    def test_second_brief_to_the_same_person_is_refused(self) -> None:
        """ゲンに 2 回渡そうとすると PersonAlreadyBriefedException で断り、最初の取り決めのまま、イベントも 1 件のまま。"""
        cast = _cast()
        cast.brief(_GEN, orientation=_ORIENTATION, imposed_goal="外へ出る。", known_people=(_SAYO,))

        with pytest.raises(PersonAlreadyBriefedException):
            cast.brief(_GEN, orientation=_ORIENTATION, imposed_goal="村に残る。", known_people=())

        assert cast.entry_of(_GEN).imposed_goal == "外へ出る。"
        assert len(cast.get_events()) == 1

    def test_entry_before_brief_is_refused(self) -> None:
        """まだ渡していない人の取り決めを聞くと PersonNotBriefedException で断る。"""
        with pytest.raises(PersonNotBriefedException):
            _cast().entry_of(_SAYO)


class TestCasting:
    """Casting が、配役のある登場人物だけを Being と名前の組にし、名前の無い組を断ることを保証する。"""

    def test_member_pairs_the_person_with_the_cast_being(self) -> None:
        """ゲンに Being being_gen を当てた配役では、ゲンの組は being_gen と名前「ゲン」になる。"""
        casting = Casting({_GEN: BeingId("being_gen")})

        assert casting.member(_GEN, "ゲン") == CastMember(_GEN, BeingId("being_gen"), "ゲン")

    def test_person_without_being_is_refused(self) -> None:
        """配役に無いサヨの組を作ろうとすると PersonNotCastException で断る。"""
        with pytest.raises(PersonNotCastException):
            Casting({_GEN: BeingId("being_gen")}).member(_SAYO, "サヨ")

    def test_blank_being_name_is_refused(self) -> None:
        """Being の名前が空白だけの組は CastValidationException で断る。紹介に使う名前が無いため。"""
        with pytest.raises(CastValidationException):
            CastMember(_GEN, BeingId("being_gen"), " ")


class TestCastMemento:
    """Cast の memento が、配役の順と渡した取り決めを作り直すことを保証する (#2346)。"""

    def test_restored_cast_keeps_the_order_and_the_briefing(self) -> None:
        """ゲンにだけ取り決めを渡した配役を memento から作り直すと、memento が元と同じで、ゲンの取り決めが読め、イベントは出ない。"""
        cast = briefed_cast()

        restored = Cast.from_memento(cast.memento())

        assert restored.memento() == cast.memento()
        assert restored.people() == (_GEN, _SAYO)
        assert (restored.entry_of(_GEN), restored.orientation_of(_GEN)) == (cast.entry_of(_GEN), ORIENTATION)
        assert restored.get_events() == []

    def test_restored_cast_still_refuses_briefing_gen_twice(self) -> None:
        """作り直した配役でも、取り決めを渡し済みのゲンにもう一度渡すと断り、まだのサヨには渡せる。"""
        restored = Cast.from_memento(briefed_cast().memento())

        with pytest.raises(PersonAlreadyBriefedException):
            restored.brief(_GEN, orientation=ORIENTATION, imposed_goal=None, known_people=())
        restored.brief(_SAYO, orientation=ORIENTATION, imposed_goal=None, known_people=())

    def test_briefing_for_someone_not_cast_is_refused(self) -> None:
        """配役にいないハルの取り決めが入った memento は、PersonNotCastException で断る。"""
        memento = briefed_cast().memento()
        stray = replace(memento.briefings[0], person=_HARU)

        with pytest.raises(PersonNotCastException):
            Cast.from_memento(replace(memento, briefings=(stray,)))

    def test_two_briefings_for_one_person_are_refused(self) -> None:
        """ゲンの取り決めが 2 つ入った memento は、CastValidationException で断る。"""
        memento = briefed_cast().memento()

        with pytest.raises(CastValidationException):
            Cast.from_memento(replace(memento, briefings=memento.briefings * 2))
