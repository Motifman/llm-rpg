from __future__ import annotations

from ai_rpg_world.being.application.learn_name_of_acquaintance import (
    LearnNameOfAcquaintance,
    LearnNameOfAcquaintanceCommand,
)
from ai_rpg_world.being.domain.acquaintance import HowKnown
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.infrastructure.in_memory_acquaintance_repository import InMemoryAcquaintanceRepository
from ai_rpg_world.being.infrastructure.in_memory_memory_turn_clock import InMemoryMemoryTurnClock
from tests.event_handoff_helpers import discard_events
from tests.support.being_scope import in_memory_being_scope

HARU = BeingId("haru")
MINE = "廃坑の山村"


class TestLearnNameOfAcquaintance:
    """LearnNameOfAcquaintance が、環境で名前を知った相手を、記憶のいまのターンで知り合いの名簿に名前つきで残すことを保証する (#2384)。"""

    def test_name_heard_in_the_environment_is_kept_from_the_current_turn(self) -> None:
        """記憶のターンが 2 のハルがゲンの名前を知ると、ハルの名簿に廃坑の山村のゲンが、2 ターン目に会って名前を知った相手として載る。"""
        acquaintances = InMemoryAcquaintanceRepository(handoff=discard_events)
        clock = InMemoryMemoryTurnClock()
        for _ in range(2):
            clock.advance_turn(HARU)
        learn = LearnNameOfAcquaintance(in_memory_being_scope(acquaintances=acquaintances, memory_turns=clock))

        learn.execute(LearnNameOfAcquaintanceCommand(being_id=HARU, environment_name=MINE, name="ゲン"))

        [gen] = acquaintances.get(HARU).acquaintances
        assert (gen.environment_name, gen.name, gen.how_known, gen.knows_name, gen.name_learned_turn) == (
            MINE,
            "ゲン",
            HowKnown.MET,
            True,
            2,
        )
