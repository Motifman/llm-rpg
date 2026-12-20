from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException


class UnknownPersonPlaceholderException(GameWorldDomainException):
    error_code = "GAME_WORLD.UNKNOWN_PERSON_PLACEHOLDER"


class NotDeclaredInThisWorldException(GameWorldDomainException):
    error_code = "GAME_WORLD.NOT_DECLARED_IN_THIS_WORLD"


class TickModuloOutOfRangeException(GameWorldDomainException):
    error_code = "GAME_WORLD.TICK_MODULO_OUT_OF_RANGE"


class FailureTextNotPastEventException(GameWorldDomainException):
    error_code = "GAME_WORLD.FAILURE_TEXT_NOT_PAST_EVENT"


class TextWhenEmptyMissingException(GameWorldDomainException):
    error_code = "GAME_WORLD.TEXT_WHEN_EMPTY_MISSING"


class TextWhenEmptyNeverShownException(GameWorldDomainException):
    error_code = "GAME_WORLD.TEXT_WHEN_EMPTY_NEVER_SHOWN"


class TextWhenEmptyBlankException(GameWorldDomainException):
    error_code = "GAME_WORLD.TEXT_WHEN_EMPTY_BLANK"


class PeopleNamesPlaceholderException(GameWorldDomainException):
    error_code = "GAME_WORLD.PEOPLE_NAMES_PLACEHOLDER"


class PeopleNamesInObjectLookException(GameWorldDomainException):
    error_code = "GAME_WORLD.PEOPLE_NAMES_IN_OBJECT_LOOK"


class ObjectValueWithoutWordsException(GameWorldDomainException):
    error_code = "GAME_WORLD.OBJECT_VALUE_WITHOUT_WORDS"


class UnusedWorldValueReadException(GameWorldDomainException):
    error_code = "GAME_WORLD.UNUSED_WORLD_VALUE_READ"


class WorldValueReadNamedAsPersonException(GameWorldDomainException):
    error_code = "GAME_WORLD.WORLD_VALUE_READ_NAMED_AS_PERSON"
