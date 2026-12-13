from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException


class WorldInconsistentException(GameWorldDomainException):
    error_code = "GAME_WORLD.WORLD_CONSISTENCY.WORLD_INCONSISTENT"
