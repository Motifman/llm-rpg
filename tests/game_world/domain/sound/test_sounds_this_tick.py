from ai_rpg_world.game_world.domain.sound import HeardSound, MadeByNoMonster, SoundLevel, SoundReach, SoundsThisTick
from ai_rpg_world.game_world.domain.value_object import MonsterId, SpotId, WorldId, WorldTick

_WORLD = WorldId("w")
_SHAFT = SpotId("shaft")
_TUNNEL = SpotId("tunnel")
_DEN = SpotId("den")
_BEAST = MonsterId("beast_1")
_BY_PEOPLE = MadeByNoMonster()


def _reach(**levels: int) -> SoundReach:
    return SoundReach(levels={SpotId(spot): SoundLevel(level) for spot, level in levels.items()})


class TestSoundsThisTickHeardAt:
    """SoundsThisTick.heard_at が、書かれた音のうち、その場所に下限以上で届いたものだけを返すことを保証する。"""

    def test_returns_sound_reaching_the_spot_at_or_above_the_level(self) -> None:
        """tunnel で鳴り den に 6 で届いた音は、den で 6 以上を聞く者に、鳴った場所・届いた大きさ・時刻つきで返る。"""
        sounds = SoundsThisTick.start(_WORLD)
        sounds.note(_TUNNEL, _reach(tunnel=8, den=6), WorldTick(3), _BY_PEOPLE)

        assert sounds.heard_at(_DEN, SoundLevel(6), _BEAST) == (
            HeardSound(origin=_TUNNEL, level=SoundLevel(6), at=WorldTick(3)),
        )

    def test_skips_sound_weaker_than_the_level_at_the_spot(self) -> None:
        """den に 5 でしか届かない音は、den で 6 以上を聞く者には返らない。鳴った場所での大きさ 8 は見ない。"""
        sounds = SoundsThisTick.start(_WORLD)
        sounds.note(_TUNNEL, _reach(tunnel=8, den=5), WorldTick(3), _BY_PEOPLE)

        assert sounds.heard_at(_DEN, SoundLevel(6), _BEAST) == ()

    def test_skips_sound_not_reaching_the_spot(self) -> None:
        """届く範囲に無い場所 (shaft) では、どれほど小さい下限でも何も返らない。"""
        sounds = SoundsThisTick.start(_WORLD)
        sounds.note(_TUNNEL, _reach(tunnel=8, den=5), WorldTick(3), _BY_PEOPLE)

        assert sounds.heard_at(_SHAFT, SoundLevel(0), _BEAST) == ()

    def test_returns_sounds_in_the_order_they_were_noted(self) -> None:
        """同じ場所に届いた音が 2 つあれば、書かれた順に返る。"""
        sounds = SoundsThisTick.start(_WORLD)
        sounds.note(_TUNNEL, _reach(tunnel=8, den=7), WorldTick(3), _BY_PEOPLE)
        sounds.note(_SHAFT, _reach(shaft=9, den=6), WorldTick(3), _BY_PEOPLE)

        assert [heard.origin for heard in sounds.heard_at(_DEN, SoundLevel(6), _BEAST)] == [_TUNNEL, _SHAFT]


class TestSoundsThisTickOwnSounds:
    """SoundsThisTick.heard_at が、聞く獣の鳴らした音を除き、ほかの獣の鳴らした音は返すことを保証する。"""

    def test_listener_does_not_hear_its_own_sound(self) -> None:
        """beast_1 が tunnel で鳴らし den に 7 で届いた音は、den で聞く beast_1 には返らない。"""
        sounds = SoundsThisTick.start(_WORLD)
        sounds.note(_TUNNEL, _reach(tunnel=8, den=7), WorldTick(3), _BEAST)

        assert sounds.heard_at(_DEN, SoundLevel(0), _BEAST) == ()

    def test_listener_hears_another_beasts_sound(self) -> None:
        """beast_2 が tunnel で鳴らした音は、den で聞く beast_1 に返る。"""
        sounds = SoundsThisTick.start(_WORLD)
        sounds.note(_TUNNEL, _reach(tunnel=8, den=7), WorldTick(3), MonsterId("beast_2"))

        assert [heard.origin for heard in sounds.heard_at(_DEN, SoundLevel(0), _BEAST)] == [_TUNNEL]


class TestSoundsThisTickClear:
    """SoundsThisTick.clear が書かれた音をすべて捨てることを保証する。"""

    def test_clear_forgets_every_noted_sound(self) -> None:
        """空にしたあとは、前に届いていた場所でも何も返らない。"""
        sounds = SoundsThisTick.start(_WORLD)
        sounds.note(_TUNNEL, _reach(tunnel=8, den=7), WorldTick(3), _BY_PEOPLE)

        sounds.clear()

        assert sounds.heard_at(_DEN, SoundLevel(0), _BEAST) == ()


class TestSoundsThisTickMemento:
    """SoundsThisTick を memento から作り直すと、書かれた音がそのまま戻ることを保証する。"""

    def test_from_memento_keeps_noted_sounds(self) -> None:
        """memento から作り直した帳簿は、元の帳簿と同じ音を同じ順で返す。"""
        sounds = SoundsThisTick.start(_WORLD)
        sounds.note(_TUNNEL, _reach(tunnel=8, den=7), WorldTick(3), _BY_PEOPLE)
        sounds.note(_SHAFT, _reach(shaft=9, den=6), WorldTick(3), _BY_PEOPLE)

        resumed = SoundsThisTick.from_memento(sounds.memento())

        assert resumed.heard_at(_DEN, SoundLevel(6), _BEAST) == sounds.heard_at(_DEN, SoundLevel(6), _BEAST)
        assert resumed.world_id == _WORLD
