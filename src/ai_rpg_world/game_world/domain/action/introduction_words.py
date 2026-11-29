from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.action.speech import SpeechContent
from ai_rpg_world.game_world.domain.declaration.verb.action_texts import ActionTextKey
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.declaration.verb.built_in_action_perceptions import BuiltInActionPerceptions
    from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import PerceptionDeclaration
    from ai_rpg_world.game_world.domain.people import NameInText


@final
@dataclass(frozen=True)
class IntroductionWords:
    content: SpeechContent

    def text_key(self) -> ActionTextKey:
        return ActionTextKey.INTRODUCE_SELF_WITH_WORDS

    def names(self) -> Mapping[str, NameInText]:
        return {"speech": self.content}

    def perceived_through(self, perceptions: BuiltInActionPerceptions) -> PerceptionDeclaration:
        return perceptions.introduction_with_words


@final
@dataclass(frozen=True)
class NoIntroductionWords:
    def text_key(self) -> ActionTextKey:
        return ActionTextKey.INTRODUCE_SELF

    def names(self) -> Mapping[str, NameInText]:
        return {}

    def perceived_through(self, perceptions: BuiltInActionPerceptions) -> PerceptionDeclaration:
        return perceptions.of_kind(ActionKind.INTRODUCE_SELF)
