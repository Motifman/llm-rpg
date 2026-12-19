from __future__ import annotations

from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException, WorldRefusal


class MonsterAlreadyDeadException(WorldRefusal):
    error_code = "GAME_WORLD.MONSTER_ALREADY_DEAD"


class MonsterNotChasingException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_NOT_CHASING"


class MonsterKillAlreadyNotedException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_KILL_ALREADY_NOTED"


class MonsterSpawnAlreadyInWorldException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_SPAWN_ALREADY_IN_WORLD"


class MonsterNeverSpawnedException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_NEVER_SPAWNED"


class MonsterHealthTiersException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_HEALTH_TIERS"
