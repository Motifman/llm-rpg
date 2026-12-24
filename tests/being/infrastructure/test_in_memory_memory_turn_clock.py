from __future__ import annotations

import pytest

from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.infrastructure.in_memory_memory_turn_clock import (
    InMemoryMemoryTurnClock,
)

RIO = BeingId("being-rio")
NOA = BeingId("being-noa")


class TestAdvancingTheTurn:
    """記憶のターン数が Being ごとに 0 から 1 手ずつ進む挙動を保証する。"""

    def test_turn_starts_at_zero(self) -> None:
        """一度も手を受け取っていない Being のターン数は 0。"""
        clock = InMemoryMemoryTurnClock()

        assert clock.current_turn(RIO) == 0

    def test_each_advance_moves_turn_by_one(self) -> None:
        """1 手を受け取るたびにターン数が 1 進み、進めたあとの値を返す。"""
        clock = InMemoryMemoryTurnClock()

        advanced = [clock.advance_turn(RIO) for _ in range(3)]

        assert advanced == [1, 2, 3]
        assert clock.current_turn(RIO) == 3

    def test_turn_is_counted_per_being(self) -> None:
        """ある Being の手は、別の Being のターン数を進めない。"""
        clock = InMemoryMemoryTurnClock()

        clock.advance_turn(RIO)

        assert clock.current_turn(NOA) == 0


class TestSeparatingTurnsOnLeaving:
    """MemoryTurnClock.separate_turns_on_leaving が、離れる前と後の出来事が同じターンに混ざらないよう、要るときだけターンを進めることを保証する (#2296)。"""

    def test_turn_is_advanced_when_written_events_are_ahead_of_it(self) -> None:
        """いまのターンが 5 で、エピソードに書いた所が 6 (5 の行動のあとに届いた観測) なら、ターンを 6 に進める。"""
        clock = InMemoryMemoryTurnClock()
        for _ in range(5):
            clock.advance_turn(RIO)

        clock.separate_turns_on_leaving(RIO, written_in_episodes_until=6)

        assert clock.current_turn(RIO) == 6

    @pytest.mark.parametrize("written", [5, 3, None])
    def test_turn_is_kept_when_nothing_is_written_ahead(self, written: int | None) -> None:
        """エピソードに書いた所がいまのターン 5 以下か、まだ何も書いていなければ、ターンは 5 のまま。"""
        clock = InMemoryMemoryTurnClock()
        for _ in range(5):
            clock.advance_turn(RIO)

        clock.separate_turns_on_leaving(RIO, written_in_episodes_until=written)

        assert clock.current_turn(RIO) == 5
