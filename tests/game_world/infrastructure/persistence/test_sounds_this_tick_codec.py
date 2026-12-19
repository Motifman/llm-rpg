"""音の帳簿 (SoundsThisTick) の memento が JSON を行き来し、知らない形の行を止めることを保証する。"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.sound import (
    MadeByNoMonster,
    NotedSound,
    SoundLevel,
    SoundReach,
    SoundsThisTickMemento,
)
from ai_rpg_world.game_world.domain.value_object import MonsterId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.infrastructure.persistence.aggregate_codecs import GAME_WORLD_CODECS
from ai_rpg_world.persistence.aggregate_codecs import StoredMementoUnreadableException

_TWO_SOUNDS = SoundsThisTickMemento(
    world_id=WorldId("mine"),
    sounds=(
        NotedSound(
            origin=SpotId("tunnel"),
            reach=SoundReach(levels={SpotId("tunnel"): SoundLevel(8), SpotId("den"): SoundLevel(6)}),
            at=WorldTick(3),
            made_by=MadeByNoMonster(),
        ),
        NotedSound(
            origin=SpotId("shaft"),
            reach=SoundReach(levels={SpotId("shaft"): SoundLevel(4)}),
            at=WorldTick(4),
            made_by=MonsterId("north_beast_1"),
        ),
    ),
)


class TestSoundsThisTickCodec:
    """音の帳簿の行の書き方と読み戻しを保証する。"""

    def test_noted_sounds_survive_a_round_trip(self) -> None:
        """人の鳴らした音と獣の鳴らした音 (届いた範囲が 2 か所と 1 か所) の帳簿は sounds_this_tick の行になり、読み戻すと同じ memento になる。"""
        stored = GAME_WORLD_CODECS.stored(_TWO_SOUNDS)

        assert (stored.kind, GAME_WORLD_CODECS.memento(stored, SoundsThisTickMemento)) == (
            "sounds_this_tick",
            _TWO_SOUNDS,
        )

    def test_reach_is_written_in_spot_name_order(self) -> None:
        """届いた範囲は、辞書に入れた順 (tunnel、den) ではなく場所の名前の順 (den、tunnel) で書く。"""
        state = json.loads(GAME_WORLD_CODECS.stored(_TWO_SOUNDS).state)

        assert [entry["spot"] for entry in state["sounds"][0]["reach"]] == ["den", "tunnel"]

    def test_row_with_an_unknown_key_is_refused(self) -> None:
        """知らないキーのある行は、そのキーの名前を添えて止まる。"""
        stored = GAME_WORLD_CODECS.stored(_TWO_SOUNDS)
        state = json.loads(stored.state)
        state["echo"] = True

        with pytest.raises(StoredMementoUnreadableException, match="echo"):
            GAME_WORLD_CODECS.memento(replace(stored, state=json.dumps(state)), SoundsThisTickMemento)
