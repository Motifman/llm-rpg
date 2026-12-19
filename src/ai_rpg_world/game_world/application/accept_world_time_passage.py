from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.application.command_scope import (
    NO_OTHER_CHANGES,
    ChangesCommittedWithTheWorld,
    CommandScope,
)
from ai_rpg_world.game_world.application.pass_world_time import pass_one_tick
from ai_rpg_world.game_world.application.settle_world_conditions import settle_in
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.refusal_code import RefusalCode
from ai_rpg_world.game_world.domain.condition.settling_occasion import SettlingOccasion
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.exception.world_progress_exception import WorldAlreadyEndedException
from ai_rpg_world.game_world.domain.monster.monsters_come_and_go import MonstersComeAndGo


@final
@dataclass(frozen=True)
class AcceptWorldTimePassageCommand:
    with_changes: ChangesCommittedWithTheWorld = NO_OTHER_CHANGES


@final
@dataclass(frozen=True)
class WorldTimePassed:
    pass


@final
@dataclass(frozen=True)
class WorldTimePassageRefused:
    code: RefusalCode


WorldTimePassageReply = WorldTimePassed | WorldTimePassageRefused


@final
class AcceptWorldTimePassage:
    """時間を進めることと落ち着かせることを 1 つの確定にする。間で落ちると、時間は進んだのにその tick の出来事が起きていない世界が残るため (#2346)。"""

    def __init__(self, scope: CommandScope, design: WorldDesign) -> None:
        self._scope = scope
        self._design = design

    def __call__(self, command: AcceptWorldTimePassageCommand) -> WorldTimePassageReply:
        return self._scope.run(self._pass_and_settle, with_changes=command.with_changes)

    def _pass_and_settle(self, session: WorldSession) -> WorldTimePassageReply:
        # 終わった世界は世界を変える前に断るので、断っても一緒に確定する変更 (巡りを閉じる、など) は残す
        try:
            pass_one_tick(session, self._design)
        except WorldAlreadyEndedException as ended:
            return WorldTimePassageRefused(RefusalCode.of(ended))
        # 世界を終わらせるのは落ち着かせだけなので、時間を進められたなら、ここで終わった世界に断られることは無い
        session.end_part()
        settle_in(session, self._design, SettlingOccasion.AFTER_WORLD_TIME_PASSED)
        # 人が次に場面を見るのはこの時点の世界。次の tick の始まりに控えると、間の行為が変えた明るさになる (D2602)
        MonstersComeAndGo.note_light_they_are_in(session.facts(), session.aggregates())
        return WorldTimePassed()
