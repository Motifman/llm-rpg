from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException


class NoJointActionPartsException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.NO_JOINT_ACTION_PARTS"


class DuplicateJointActionPartException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.DUPLICATE_JOINT_ACTION_PART"


class DuplicateArgumentNameException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.DUPLICATE_ARGUMENT_NAME"


class DuplicateArgumentWritesException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.DUPLICATE_ARGUMENT_WRITES"


class NotBuiltInActionPerceptionException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.NOT_BUILT_IN_ACTION_PERCEPTION"


class PersonInNoticeTextException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.PERSON_IN_NOTICE_TEXT"


class PerceptionOfKindNotDeclaredException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.PERCEPTION_OF_KIND_NOT_DECLARED"


class BlankItemNameJoinerException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.BLANK_ITEM_NAME_JOINER"


class AnnouncementInBuiltInActionPerceptionException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.ANNOUNCEMENT_IN_BUILT_IN_ACTION_PERCEPTION"


class UnfilledNameInBuiltInActionPerceptionException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.UNFILLED_NAME_IN_BUILT_IN_ACTION_PERCEPTION"


class TargetTextWithoutTargetException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.TARGET_TEXT_WITHOUT_TARGET"


class TargetTextNotFittingTargetException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.TARGET_TEXT_NOT_FITTING_TARGET"


class ActionTextMissingException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.ACTION_TEXT_MISSING"


class UnfilledNameInActionTextException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.UNFILLED_NAME_IN_ACTION_TEXT"


class UnfilledNameInSeenArrivingException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.UNFILLED_NAME_IN_SEEN_ARRIVING"


class PartNotFittingSeenArrivingException(GameWorldDomainException):
    error_code = "GAME_WORLD.VERB_DECLARATION.PART_NOT_FITTING_SEEN_ARRIVING"
