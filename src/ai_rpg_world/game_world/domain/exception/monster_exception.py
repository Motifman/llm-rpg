from __future__ import annotations

from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException, WorldRefusal


class MonsterAlreadyDeadException(WorldRefusal):
    error_code = "GAME_WORLD.MONSTER_ALREADY_DEAD"


class MonsterKillAlreadyNotedException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_KILL_ALREADY_NOTED"


class MonsterArrivalNotPerceivedException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_ARRIVAL_NOT_PERCEIVED"


class MonsterHealthTiersException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_HEALTH_TIERS"
