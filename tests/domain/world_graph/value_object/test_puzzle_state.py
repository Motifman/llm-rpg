"""PuzzleState が、欠けた宣言を断り、作ったあとに変わらないことを保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.domain.world_graph.value_object.puzzle_state import PuzzleState


def _combination_lock(code: str = "1234", max_attempts: int | None = None) -> PuzzleState:
    return PuzzleState(
        puzzle_type="combination_lock",
        solution=tuple(code),
        max_attempts=max_attempts,
    )


class TestPuzzleStateValidation:
    """PuzzleState のバリデーションテスト"""

    def test_empty_puzzle_type_raises(self) -> None:
        """空のpuzzle_typeでValueErrorが発生すること"""
        with pytest.raises(ValueError, match="puzzle_type cannot be empty"):
            PuzzleState(puzzle_type="", solution=("1",))

    def test_empty_solution_raises(self) -> None:
        """空のsolutionでValueErrorが発生すること"""
        with pytest.raises(ValueError, match="solution cannot be empty"):
            PuzzleState(puzzle_type="combination_lock", solution=())

    def test_puzzle_state_is_frozen(self) -> None:
        """PuzzleStateがfrozenであること"""
        ps = _combination_lock()
        with pytest.raises(AttributeError):
            ps.is_solved = True  # type: ignore[misc]
