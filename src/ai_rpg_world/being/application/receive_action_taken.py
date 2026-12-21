from __future__ import annotations

from dataclasses import dataclass

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.application.names_for_people import text_naming_people
from ai_rpg_world.being.contract import ActionTaken, Observation, OwnAction
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.short_term_memory import AttemptTaken


@dataclass(frozen=True)
class ReceiveActionTakenCommand:
    """``noticed`` は、その行為について本人が知ったことの観測。経路は ``OwnAction``。知ったことが無ければ None。

    ``warnings`` は、環境が行為に使わなかった引数の警告。経路は ``OwnAction``。

    ``said`` は、行為をしながら本人が言った一言。経路は ``OwnAction``。
    """

    being_id: BeingId
    taken: ActionTaken
    noticed: Observation | None = None
    warnings: tuple[Observation, ...] = ()
    said: tuple[Observation, ...] = ()

    def __post_init__(self) -> None:
        if self.noticed is not None and not isinstance(self.noticed.route, OwnAction):
            raise ValueError("what was noticed about one's own action must come through the OwnAction route")
        if any(not isinstance(warning.route, OwnAction) for warning in self.warnings):
            raise ValueError("a warning about one's own action must come through the OwnAction route")
        if any(not isinstance(words.route, OwnAction) for words in self.said):
            raise ValueError("what was said by oneself must come through the OwnAction route")


class ReceiveActionTaken:
    def __init__(self, scope: BeingScope) -> None:
        self._scope = scope

    def execute(self, command: ReceiveActionTakenCommand) -> None:
        self._scope.run(lambda session: self._execute(session, command))

    def _execute(self, session: BeingSession, command: ReceiveActionTakenCommand) -> None:
        memory = session.short_term_memories().get(command.being_id)
        turn = session.memory_turns().current_turn(command.being_id)
        # 行為より先に言うので、行動の行より前に置く (D2690)
        for words in command.said:
            memory.perceive(words.with_people_named(text_naming_people), current_turn=turn)
        # 呼び名は受け取ったときのもので埋める。観測と同じく、あとで名前を知っても記憶は書き換えない
        memory.receive_response(AttemptTaken(command.taken.with_people_named(text_naming_people)), current_turn=turn)
        # 行為の結果より先に置く。結果を読む前に、書いた引数が使われなかったと分かるように
        for warning in command.warnings:
            memory.perceive(warning.with_people_named(text_naming_people), current_turn=turn)
        if command.noticed is not None:
            memory.perceive(command.noticed.with_people_named(text_naming_people), current_turn=turn)
        session.short_term_memories().save(memory)


__all__ = ["ReceiveActionTaken", "ReceiveActionTakenCommand"]
