from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.condition.condition import Condition
from ai_rpg_world.game_world.domain.declaration.spot import PassageDeclaration


@final
@dataclass(frozen=True)
class PassageTraversalDeclaration:
    passage: PassageDeclaration
    condition: Condition

    def keeps_monsters_out(self) -> bool:
        requirements = self.condition.requirements()
        # 人を読む条件 (荷・鍵・体) はモンスターには当てはめようがないので、通れないものとする。作者が人だけの抜け道を書けるように (monster.md)。
        # くじの条件も通れないものとする。モンスターが道を探すたびにくじを引くと、モンスターのいる世界の乱数の並びが道の探し方に左右される
        return bool(requirements.subjects) or requirements.uses_chance
