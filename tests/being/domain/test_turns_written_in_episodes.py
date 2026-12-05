import pytest

from ai_rpg_world.being.domain.turns_written_in_episodes import TurnSpan, TurnsWrittenInEpisodes
from ai_rpg_world.domain.being.exception.being_exceptions import ShortTermMemoryValidationException


class TestTurnSpan:
    """TurnSpan が、始まりと終わりのターンを持つ範囲として、逆向きや負のターンを断ることを保証する。"""

    def test_span_ending_before_it_starts_is_rejected(self) -> None:
        """ターン 5 から 3 までの範囲は作れず、ShortTermMemoryValidationException を投げる。"""
        with pytest.raises(ShortTermMemoryValidationException):
            TurnSpan(first_turn=5, until_turn=3)

    def test_negative_turn_is_rejected(self) -> None:
        """始まりに負のターンを渡すと ShortTermMemoryValidationException を投げる。"""
        with pytest.raises(ShortTermMemoryValidationException):
            TurnSpan(first_turn=-1, until_turn=3)


class TestTurnsWrittenInEpisodes:
    """TurnsWrittenInEpisodes が、エピソードに書いたターンの範囲を重ねずに覚え、ある範囲と重なるかを答えることを保証する。"""

    def test_nothing_written_has_no_last_turn(self) -> None:
        """まだ何も書いていなければ、最後に書いたターンは None で、どの範囲とも重ならない。"""
        written = TurnsWrittenInEpisodes()

        assert written.until_turn is None
        assert written.overlaps(TurnSpan(first_turn=1, until_turn=10)) is False

    def test_range_below_a_later_written_range_does_not_overlap(self) -> None:
        """ターン 11〜20 だけを書いたとき、ターン 1〜10 の範囲とは重ならない。最後に書いたターンは 20。"""
        written = TurnsWrittenInEpisodes().with_span(TurnSpan(first_turn=11, until_turn=20))

        assert written.overlaps(TurnSpan(first_turn=1, until_turn=10)) is False
        assert written.until_turn == 20

    def test_range_sharing_one_turn_overlaps(self) -> None:
        """ターン 11〜20 を書いたとき、ターン 5〜11 の範囲はターン 11 で重なる。"""
        written = TurnsWrittenInEpisodes().with_span(TurnSpan(first_turn=11, until_turn=20))

        assert written.overlaps(TurnSpan(first_turn=5, until_turn=11)) is True

    def test_adjacent_ranges_are_kept_as_one(self) -> None:
        """ターン 11〜20 のあとにターン 1〜10 を書くと、ターン 1〜20 の 1 つの範囲として覚える。"""
        written = (
            TurnsWrittenInEpisodes()
            .with_span(TurnSpan(first_turn=11, until_turn=20))
            .with_span(TurnSpan(first_turn=1, until_turn=10))
        )

        assert written.spans == (TurnSpan(first_turn=1, until_turn=20),)

    def test_separate_ranges_are_kept_in_turn_order(self) -> None:
        """ターン 11〜20 のあとにターン 1〜5 を書くと、間のターン 6〜10 は書いていないまま、ターンの順に 2 つ覚える。"""
        written = (
            TurnsWrittenInEpisodes()
            .with_span(TurnSpan(first_turn=11, until_turn=20))
            .with_span(TurnSpan(first_turn=1, until_turn=5))
        )

        assert written.spans == (TurnSpan(first_turn=1, until_turn=5), TurnSpan(first_turn=11, until_turn=20))
        assert written.overlaps(TurnSpan(first_turn=6, until_turn=10)) is False

    def test_up_to_counts_every_turn_until_then_as_written(self) -> None:
        """up_to(12) は、ターン 0〜12 を書いたものとして扱う。範囲を覚える前の印 12 を読み直すときの形。"""
        written = TurnsWrittenInEpisodes.up_to(12)

        assert written.overlaps(TurnSpan(first_turn=1, until_turn=3)) is True
        assert written.overlaps(TurnSpan(first_turn=13, until_turn=20)) is False
        assert written.until_turn == 12

    def test_overlapping_or_unordered_spans_are_rejected(self) -> None:
        """重なる範囲や、ターンの順に並んでいない範囲をそのまま渡すと ShortTermMemoryValidationException を投げる。"""
        with pytest.raises(ShortTermMemoryValidationException):
            TurnsWrittenInEpisodes(spans=(TurnSpan(first_turn=5, until_turn=10), TurnSpan(first_turn=1, until_turn=6)))
