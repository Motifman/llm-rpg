from __future__ import annotations

from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException


class MonsterArrivalNotPerceivedException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_ARRIVAL_NOT_PERCEIVED"
