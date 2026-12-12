from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import SeenByNoOne
from ai_rpg_world.game_world.domain.declaration.verb.seen_arriving import SeenArriving
from ai_rpg_world.game_world.domain.declaration.verb.sound_declaration import SoundDeclaration
from ai_rpg_world.game_world.domain.exception.perception_exception import SeenByNoOneNotAllowedException
from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    PartNotFittingSeenArrivingException,
    UnfilledNameInSeenArrivingException,
)
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception import SightStimulus, SoundStimulus
from ai_rpg_world.game_world.domain.sound.loudness import Loudness
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId, SpotId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from tests.game_world.support.verb_declarations_for_tests import (
    bell_rung_for_everyone,
    lever_pulled_quietly,
    seen_clearly_only,
)

_ENGINE_ROOM = SpotId("engine_room")
_HAL = PersonId("hal")


def _crawled_out(clear: str = "{actor}が通気口から這い出してきた。") -> SeenArriving:
    return SeenArriving(replace(lever_pulled_quietly(), witness=seen_clearly_only(clear)))


class TestSeenArrivingNames:
    """SeenArriving が、書ける名前を瞬間移動した人 ({actor}) と着いた先 ({destination}) に限ることを保証する。"""

    def test_actor_and_destination_can_be_named(self) -> None:
        """目撃の文に {actor} と {destination} を書いても、そのまま宣言として作れる。"""
        seen = _crawled_out("{actor}が{destination}の通気口から這い出してきた。")

        assert seen.perception.placeholders() == frozenset({"actor", "destination"})

    def test_naming_the_origin_raises(self) -> None:
        """目撃の文に {origin} を書くと、瞬間移動には来た道が無く埋められないので UnfilledNameInSeenArrivingException を投げる。"""
        with pytest.raises(UnfilledNameInSeenArrivingException, match="origin"):
            _crawled_out("{actor}が{origin}から這い出してきた。")

    def test_naming_someone_in_the_sound_that_is_not_filled_raises(self) -> None:
        """音の文に {target} を書いても、埋める人がいないので UnfilledNameInSeenArrivingException を投げる。"""
        sound = SoundDeclaration(
            Loudness.WHISPER,
            clear=TextWithUnassignedPeople("{target}の近くで金属が擦れた。"),
            muffled=TextWithUnassignedPeople("金属が擦れた。"),
        )

        with pytest.raises(UnfilledNameInSeenArrivingException, match="target"):
            SeenArriving(replace(lever_pulled_quietly(), sound=sound))


class TestSeenArrivingParts:
    """SeenArriving が、着いた先で見える・聞こえる文のほかの部品 (相手・知らせ・失敗) を書かせないことを保証する。"""

    def test_target_text_raises(self) -> None:
        """相手の文を書くと、瞬間移動には相手がいないので PartNotFittingSeenArrivingException を投げる。"""
        with pytest.raises(PartNotFittingSeenArrivingException, match="target"):
            SeenArriving(replace(lever_pulled_quietly(), target=seen_clearly_only("{actor}が出てきた。")))

    def test_announcement_raises(self) -> None:
        """知らせ (announcement) を書くと、着いた先の見え方では届けないので PartNotFittingSeenArrivingException を投げる。"""
        with pytest.raises(PartNotFittingSeenArrivingException, match="announce"):
            SeenArriving(bell_rung_for_everyone())

    def test_failure_text_raises(self) -> None:
        """失敗したときの文 (on_failure) を書くと、瞬間移動は失敗しないので PartNotFittingSeenArrivingException を投げる。"""
        with pytest.raises(PartNotFittingSeenArrivingException, match="fail"):
            SeenArriving(replace(lever_pulled_quietly(), on_failure=seen_clearly_only("何も起きなかった。")))

    def test_unseen_witness_raises(self) -> None:
        """目撃の文の代わりに誰にも見えない (SeenByNoOne) と書くと、見せないなら seen_arriving を書かなければよいので SeenByNoOneNotAllowedException を投げる。"""
        with pytest.raises(SeenByNoOneNotAllowedException, match="cannot be unseen"):
            SeenArriving(replace(lever_pulled_quietly(), witness=SeenByNoOne()))


class TestSeenArrivingStimuli:
    """SeenArriving.seen_at が、着いた先で、着いた本人を除いて見える刺激と聞こえる刺激を作ることを保証する。"""

    def test_sight_is_at_the_destination_and_withheld_from_the_arriver(self) -> None:
        """機関室に着いたハルの見え方は、機関室の見える刺激 1 つで、{destination} は機関室の呼び名で埋まり、ハル本人には届けない。"""
        [sight] = _crawled_out("{actor}が{destination}の通気口から這い出してきた。").seen_at(
            _ENGINE_ROOM, PersonBody(_HAL), DisplayName("機関室"), WorldTick(4)
        )

        assert isinstance(sight, SightStimulus)
        assert (sight.where, sight.at, sight.withheld_from) == (_ENGINE_ROOM, WorldTick(4), frozenset({_HAL}))
        assert sight.witness.clear.template.template == "{actor}が機関室の通気口から這い出してきた。"

    def test_written_sound_is_heard_too(self) -> None:
        """音を書くと、見える刺激のあとに機関室の聞こえる刺激が続き、これもハル本人には届けない。"""
        sound = SoundDeclaration(
            Loudness.WHISPER,
            clear=TextWithUnassignedPeople("金属の擦れる音がした。"),
            muffled=TextWithUnassignedPeople("どこかで金属が擦れた。"),
        )
        seen = SeenArriving(replace(lever_pulled_quietly(), sound=sound))

        [_, heard] = seen.seen_at(_ENGINE_ROOM, PersonBody(_HAL), DisplayName("機関室"), WorldTick(4))

        assert isinstance(heard, SoundStimulus)
        assert (heard.withheld_from, heard.loudness) == (frozenset({_HAL}), Loudness.WHISPER)

    def test_sight_is_delivered_even_with_others_but_sound_is_not(self) -> None:
        """見える刺激は、同じまとまりのほかの知覚と重なっても届ける印 (always_delivered) を持ち、聞こえる刺激は持たない。"""
        sound = SoundDeclaration(
            Loudness.WHISPER,
            clear=TextWithUnassignedPeople("金属の擦れる音がした。"),
            muffled=TextWithUnassignedPeople("どこかで金属が擦れた。"),
        )
        seen = SeenArriving(replace(lever_pulled_quietly(), sound=sound))

        [sight, heard] = seen.seen_at(_ENGINE_ROOM, PersonBody(_HAL), DisplayName("機関室"), WorldTick(4))

        assert isinstance(sight, SightStimulus) and sight.always_delivered
        assert isinstance(heard, SoundStimulus) and not heard.always_delivered
