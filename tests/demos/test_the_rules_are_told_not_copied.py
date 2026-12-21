"""会議の投票で、名指しの票が棄権の数を上回ったときだけ追放されることを保証する。"""

from __future__ import annotations

from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.domain.world_graph.service.vote_tally import resolve_vote


class TestEjectionByVotes:
    """resolve_vote が、最多票と棄権の数を比べて追放する人を決めることを保証する。"""

    def test_one_vote_against_two_abstentions_ejects_no_one(self) -> None:
        """1 票の名指しに棄権が 2 票あると、誰も追放されない。"""
        mori, hagi, kuze = PlayerId(1), PlayerId(5), PlayerId(3)
        ballots = {mori: kuze, hagi: None, kuze: None}

        result = resolve_vote(ballots)

        assert result.counts == {kuze: 1}
        assert result.skip_count == 2
        assert result.ejected_player_id is None

    def test_two_votes_without_abstention_eject_the_named_person(self) -> None:
        """2 人が同じ人を名指しし、棄権が無いと、その人が追放される。"""
        a, b, c = (PlayerId(i) for i in (1, 2, 3))

        result = resolve_vote({a: c, b: c})

        assert result.ejected_player_id == c
