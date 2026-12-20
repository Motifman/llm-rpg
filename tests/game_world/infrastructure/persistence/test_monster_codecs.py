"""獣の個体 (Monster) と湧きの帳簿 (MonsterSpawnRecords) の memento が JSON を行き来し、知らない形の行を止めることを保証する。"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.monster import (
    Chasing,
    Fleeing,
    Investigating,
    MonsterInLight,
    MonsterKill,
    MonsterMemento,
    MonsterSpawnRecordsMemento,
    MonsterState,
    Resting,
    Returning,
    Searching,
    SpawnedMonster,
)
from ai_rpg_world.game_world.domain.value_object import (
    HitPoints,
    MonsterId,
    MonsterNumber,
    MonsterSpawnId,
    MonsterSpecId,
    PersonId,
    SpotId,
    WorldId,
    WorldTick,
)
from ai_rpg_world.game_world.infrastructure.persistence.aggregate_codecs import GAME_WORLD_CODECS
from ai_rpg_world.persistence.aggregate_codecs import StoredMemento, StoredMementoUnreadableException

_DAMAGED_BEAST = MonsterMemento(
    monster_id=MonsterId("south_beast_2"),
    spec=MonsterSpecId("mine_beast"),
    spawn=MonsterSpawnId("south_beast"),
    number=MonsterNumber(3),
    hp=HitPoints(current=45, maximum=60),
    state=Resting(),
)
_TWO_KILLS = MonsterSpawnRecordsMemento(
    world_id=WorldId("mine"),
    spawned=(
        SpawnedMonster(MonsterId("north_beast_1"), MonsterSpawnId("north_beast"), in_world=False),
        SpawnedMonster(MonsterId("south_beast_2"), MonsterSpawnId("south_beast"), in_world=True),
    ),
    kills=(
        MonsterKill(MonsterId("south_beast_2"), MonsterSpawnId("south_beast"), PersonId("haru"), WorldTick(7)),
        MonsterKill(MonsterId("north_beast_1"), MonsterSpawnId("north_beast"), PersonId("mio"), WorldTick(9)),
    ),
    in_light=(MonsterInLight(MonsterId("south_beast_2"), SpotId("south_drift"), Lighting.DARK),),
)
_MEMENTOS: dict[str, object] = {"monster": _DAMAGED_BEAST, "monster_spawn_records": _TWO_KILLS}


def _with_state(stored: StoredMemento, change: dict[str, object]) -> StoredMemento:
    state = json.loads(stored.state)
    state.update(change)
    return replace(stored, state=json.dumps(state))


class TestRoundTrip:
    """獣の memento を行にして読み戻すと、同じ memento になることを保証する。"""

    @pytest.mark.parametrize("kind", sorted(_MEMENTOS))
    def test_changed_memento_survives_a_round_trip(self, kind: str) -> None:
        """痛手を受けた個体 (HP 45/60、番号 3) も、湧いた個体 2 匹 (1 匹は世界を離れた) と倒された記録 2 件と獣のいた場所の明るさの帳簿も、その種類の行になり、読み戻すと同じ memento になる。"""
        memento = _MEMENTOS[kind]

        stored = GAME_WORLD_CODECS.stored(memento)

        assert (stored.kind, GAME_WORLD_CODECS.memento(stored, type(memento))) == (kind, memento)

    @pytest.mark.parametrize(
        "state",
        [
            Resting(),
            Investigating(spot=SpotId("rest"), since=WorldTick(2)),
            Chasing(prey=PersonId("haru")),
            Chasing(prey=PersonId("haru"), following=SpotId("rest")),
            Searching(spot=SpotId("rest"), since=WorldTick(5)),
            Returning(),
            Fleeing(threat=PersonId("mio"), last_seen=WorldTick(3)),
        ],
    )
    def test_every_monster_state_survives_a_round_trip(self, state: MonsterState) -> None:
        """休む・調べに行く・追う (追う先の有無とも)・探す・帰る・逃げる のどの状態も、読み戻すと同じ状態になる。"""
        memento = replace(_DAMAGED_BEAST, state=state)

        assert GAME_WORLD_CODECS.memento(GAME_WORLD_CODECS.stored(memento), MonsterMemento) == memento

    def test_last_attack_survives_a_round_trip(self) -> None:
        """tick 4 に最後に襲った個体は、読み戻しても最後に襲ったのが tick 4 のまま。"""
        memento = replace(_DAMAGED_BEAST, last_attack=WorldTick(4))

        assert GAME_WORLD_CODECS.memento(GAME_WORLD_CODECS.stored(memento), MonsterMemento) == memento

    def test_monster_hp_and_state_are_written_under_their_keys(self) -> None:
        """個体の HP は current と maximum で、状態は休んでいる印 resting で書く。"""
        state = json.loads(GAME_WORLD_CODECS.stored(_DAMAGED_BEAST).state)

        assert (state["hp"], state["state"]) == ({"current": 45, "maximum": 60}, {"resting": {}})


class TestUnreadableRows:
    """獣の行のうち知らない形のものを、読み捨てずに止めることを保証する。"""

    @pytest.mark.parametrize("kind", sorted(_MEMENTOS))
    def test_row_with_an_unknown_key_is_refused(self, kind: str) -> None:
        """知らないキーのある行は、そのキーの名前を添えて止まる。"""
        stored = _with_state(GAME_WORLD_CODECS.stored(_MEMENTOS[kind]), {"mood": "calm"})

        with pytest.raises(StoredMementoUnreadableException, match="mood"):
            GAME_WORLD_CODECS.memento(stored, type(_MEMENTOS[kind]))

    def test_unknown_monster_state_is_refused(self) -> None:
        """知らない印の状態 (sleepwalking) の行は、その印を添えて止まる。"""
        stored = _with_state(GAME_WORLD_CODECS.stored(_DAMAGED_BEAST), {"state": {"sleepwalking": {}}})

        with pytest.raises(StoredMementoUnreadableException, match="sleepwalking"):
            GAME_WORLD_CODECS.memento(stored, MonsterMemento)

    def test_spawn_records_from_before_spawned_monsters_were_kept_are_refused(self) -> None:
        """湧いた個体を持たない版 1 の帳簿の行は、版が合わないので止まる (続きから回せない)。"""
        stored = replace(GAME_WORLD_CODECS.stored(_TWO_KILLS), version=1)

        with pytest.raises(StoredMementoUnreadableException):
            GAME_WORLD_CODECS.memento(stored, MonsterSpawnRecordsMemento)
