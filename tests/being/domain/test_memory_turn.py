from __future__ import annotations

import pytest

from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.memory_turn import MemoryTurn, MemoryTurnMemento
from ai_rpg_world.domain.being.exception.being_exceptions import (
    BeingValidationException,
    MemoryTurnValidationException,
)

GEN = BeingId("being_gen")


class TestMemoryTurn:
    """MemoryTurn が、Being の記憶のターン数を 0 から 1 ずつ進めることを保証する。"""

    def test_turn_starts_at_zero_and_advances_by_one(self) -> None:
        """始めたばかりのターンは 0 で、2 回進めると 2 になる。"""
        turn = MemoryTurn.start(GEN)

        turn.advance()
        turn.advance()

        assert turn.turn == 2

    @pytest.mark.parametrize("value", [-1, True, "3"])
    def test_turn_must_be_an_int_not_below_zero(self, value: object) -> None:
        """負の数、真偽値、文字列のターンを渡すと MemoryTurnValidationException を投げる。"""
        with pytest.raises(MemoryTurnValidationException):
            MemoryTurn(GEN, value)  # type: ignore[arg-type]

    def test_being_id_must_be_a_being_id(self) -> None:
        """BeingId でない値を持ち主に渡すと BeingValidationException を投げる。"""
        with pytest.raises(BeingValidationException):
            MemoryTurn("being_gen")  # type: ignore[arg-type]


class TestSeparatingOnLeaving:
    """MemoryTurn.separate_on_leaving が、離れる前と後の出来事が同じターンに混ざらないよう、要るときだけ進めることを保証する (#2296)。"""

    def test_advances_when_written_events_are_ahead(self) -> None:
        """ターン 5 で、エピソードに書いた所が 6 なら、ターンを 6 に進める。"""
        turn = MemoryTurn(GEN, 5)

        turn.separate_on_leaving(written_in_episodes_until=6)

        assert turn.turn == 6

    @pytest.mark.parametrize("written", [5, 3, None])
    def test_keeps_the_turn_when_nothing_is_written_ahead(self, written: int | None) -> None:
        """エピソードに書いた所がターン 5 以下か、まだ何も書いていなければ、ターンは 5 のまま。"""
        turn = MemoryTurn(GEN, 5)

        turn.separate_on_leaving(written_in_episodes_until=written)

        assert turn.turn == 5


class TestMemoryTurnMemento:
    """MemoryTurn の memento が、ターン数をそのまま作り直せることを保証する (#2346)。"""

    def test_memento_round_trips(self) -> None:
        """3 回進めたターンを memento から作り直すと、ターンは 3 で、memento が元と同じ。"""
        turn = MemoryTurn.start(GEN)
        for _ in range(3):
            turn.advance()

        restored = MemoryTurn.from_memento(turn.memento())

        assert restored.memento() == turn.memento()
        assert (restored.being_id, restored.turn) == (GEN, 3)

    def test_memento_refuses_a_negative_turn(self) -> None:
        """負のターンの memento は作れず、MemoryTurnValidationException を投げる。読み戻した行の誤りを、集約を作る前に止めるため。"""
        with pytest.raises(MemoryTurnValidationException):
            MemoryTurnMemento(being_id=GEN, turn=-1)
