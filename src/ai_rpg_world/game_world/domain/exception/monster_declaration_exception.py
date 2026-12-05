from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException


class MonsterAttackIntervalBelowOneException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_ATTACK_INTERVAL_BELOW_ONE"


class MonsterDropCountBelowOneException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_DROP_COUNT_BELOW_ONE"


class MonsterSpawnCountBelowOneException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_SPAWN_COUNT_BELOW_ONE"


class MonsterPerceptionNotFittingException(GameWorldDomainException):
    error_code = "GAME_WORLD.MONSTER_PERCEPTION_NOT_FITTING"
