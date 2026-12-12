from __future__ import annotations

from dataclasses import dataclass
from typing import final

from ai_rpg_world.game_world.domain.action.action_attempt import ActorRequirement, Exertion
from ai_rpg_world.game_world.domain.action.argument_declaration import ArgumentDeclaration
from ai_rpg_world.game_world.domain.condition.condition import Condition
from ai_rpg_world.game_world.domain.condition.text_with_world_values import TextWithWorldValues
from ai_rpg_world.game_world.domain.declaration.verb.default_duration import DefaultDuration
from ai_rpg_world.game_world.domain.declaration.verb.perception_declaration import PerceptionDeclaration
from ai_rpg_world.game_world.domain.effect.effect import Effect
from ai_rpg_world.game_world.domain.exception.verb_declaration_exception import (
    DuplicateArgumentNameException,
    DuplicateArgumentWritesException,
)
from ai_rpg_world.game_world.domain.value_object import DisplayName, InteractionId, Ticks


@final
@dataclass(frozen=True)
class InteractionDeclaration:
    interaction_id: InteractionId
    display_label: DisplayName
    precondition: Condition
    effect: Effect
    success_text: TextWithWorldValues
    exertion: Exertion
    actor_requirement: ActorRequirement
    perceived_as: PerceptionDeclaration
    reaches_unseen: bool
    duration: Ticks | DefaultDuration
    allows_stealth: bool
    arguments: tuple[ArgumentDeclaration, ...]
    hidden_while_unmet: bool

    def __post_init__(self) -> None:
        names = [argument.name for argument in self.arguments]
        if len(set(names)) != len(names):
            raise DuplicateArgumentNameException(
                f"InteractionDeclaration {self.interaction_id.value} declares the same argument name twice"
            )
        # 知らせの相手は行為の前の世界で選ぶもので、操作には選ぶ人がいない。結果の知らせは出来事・反応の notice に書く
        self.perceived_as.refuse_announcement(f"{self.interaction_id.value} has no one chosen to announce to")
        if self.allows_stealth:
            self.perceived_as.require_seen_by_someone(
                f"{self.interaction_id.value} allows stealth, which only someone watching may notice"
            )
        self._refuse_arguments_writing_the_same_words()

    # 断りの文は引数を「何を書くか」で呼ぶので、同じ言い方が 2 つあるとどちらの引数のことか分からない (#2482)
    def _refuse_arguments_writing_the_same_words(self) -> None:
        names_by_writes: dict[DisplayName, list[str]] = {}
        for argument in self.arguments:
            names_by_writes.setdefault(argument.writes, []).append(argument.name.value)
        for writes, names in names_by_writes.items():
            if len(names) > 1:
                raise DuplicateArgumentWritesException(
                    f"InteractionDeclaration {self.interaction_id.value}: arguments "
                    f"{', '.join(repr(name) for name in names)} write the same words {writes.text!r}; "
                    "give each argument different words to write"
                )
