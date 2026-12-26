from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import final

from ai_rpg_world.game_world.domain.action.common_rule_refusal import (
    Busy,
    CommonRuleRefusal,
    CommonRuleRefusalKind,
    NotAllowedInThisStage,
)
from ai_rpg_world.game_world.domain.action.refusal_code import RefusalCode
from ai_rpg_world.game_world.domain.condition.condition import FailureReason, HiddenFailure
from ai_rpg_world.game_world.domain.exception.action_exception import (
    MissingCommonRuleRefusalTextException,
    UnknownPersonInRefusalTextException,
)
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import PersonId

_ACTOR = "actor"
_DOING = "doing"


@final
@dataclass(frozen=True)
class RefusalTexts:
    common_rules: Mapping[CommonRuleRefusalKind, TextWithUnassignedPeople]
    world_state: Mapping[RefusalCode, TextWithUnassignedPeople]
    hidden: TextWithUnassignedPeople
    unlisted: TextWithUnassignedPeople

    def __post_init__(self) -> None:
        missing = sorted(kind.name for kind in set(CommonRuleRefusalKind) - self.common_rules.keys())
        if missing:
            raise MissingCommonRuleRefusalTextException(f"RefusalTexts.common_rules lacks {missing}")
        texts = (
            *((text, _allowed_in(kind)) for kind, text in self.common_rules.items()),
            *((text, {_ACTOR}) for text in (*self.world_state.values(), self.hidden, self.unlisted)),
        )
        for text, allowed in texts:
            unknown = sorted(text.placeholders() - allowed)
            if unknown:
                raise UnknownPersonInRefusalTextException(
                    f"this refusal text can name only {sorted(allowed)}, but {text.template!r} names {unknown}"
                )
        object.__setattr__(self, "common_rules", MappingProxyType(dict(self.common_rules)))
        object.__setattr__(self, "world_state", MappingProxyType(dict(self.world_state)))

    def common_rule_text(self, refusal: CommonRuleRefusal, actor: PersonId) -> TextAboutPeople:
        text = self.common_rules[refusal.kind()]
        if isinstance(refusal, NotAllowedInThisStage):
            text = text.followed_by(refusal.told_when_not_allowed)
        if isinstance(refusal, Busy):
            return text.about_with_text(_DOING, refusal.doing, {_ACTOR: actor})
        return _about_actor(text, actor)

    def world_state_text(self, code: RefusalCode, actor: PersonId) -> TextAboutPeople:
        return _about_actor(self.world_state.get(code, self.unlisted), actor)

    def precondition_text(self, failure: FailureReason | HiddenFailure, actor: PersonId) -> TextAboutPeople:
        if isinstance(failure, FailureReason) and isinstance(failure.text, TextAboutPeople):
            return failure.text
        return _about_actor(self.hidden, actor)


def _allowed_in(kind: CommonRuleRefusalKind) -> set[str]:
    return {_ACTOR, _DOING} if kind is CommonRuleRefusalKind.BUSY else {_ACTOR}


def _about_actor(text: TextWithUnassignedPeople, actor: PersonId) -> TextAboutPeople:
    return text.about({_ACTOR: actor} if _ACTOR in text.placeholders() else {})
