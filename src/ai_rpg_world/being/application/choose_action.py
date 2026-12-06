"""作業記憶と行動の選択肢から、LLM で行動を選ぶ。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol, final
from uuid import uuid4

from ai_rpg_world.being.application.action_tools import ActionTools
from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.application.closest_tool_name import unsupported_tool_failure
from ai_rpg_world.being.application.current_working_memory import CurrentWorkingMemory
from ai_rpg_world.being.application.episode_index_revision_tool import (
    EpisodeIndexRevisionOutcome,
    index_revision_call_text,
)
from ai_rpg_world.being.application.episode_recall_tool import recall_call_text
from ai_rpg_world.being.application.memory_writing_in_background import MemoryWritingInBackground
from ai_rpg_world.being.application.names_for_people import name_for
from ai_rpg_world.being.application.own_action_noticed import own_action_noticed
from ai_rpg_world.being.application.own_tool_summary import own_tool_summary
from ai_rpg_world.being.application.recall_episodes import RecallEpisodes, RecallEpisodesCommand
from ai_rpg_world.being.application.rechoose_name import NameRechoice, NamesMatched, RechooseName
from ai_rpg_world.being.application.remember_visited_place import RememberVisitedPlace, RememberVisitedPlaceCommand
from ai_rpg_world.being.application.revise_episode_index import ReviseEpisodeIndex, ReviseEpisodeIndexCommand
from ai_rpg_world.being.application.unwritten_memo_text import memo_notice_lines
from ai_rpg_world.being.application.working_memory_text import message_text, system_prompt_text
from ai_rpg_world.being.application.write_memos import WriteMemos, WriteMemosCommand
from ai_rpg_world.being.contract import (
    ActionChoices,
    ActionTaken,
    AgentMove,
    Description,
    FrozenJsonObject,
    Here,
    Observation,
    ObservedTime,
    OfferedBeingTools,
    Orientation,
    PersonInText,
    Scene,
    TextWithPeople,
)
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.short_term_memory import (
    AttemptTaken,
    ShortTermMemoryRepository,
)
from ai_rpg_world.being.domain.working_memory import Closing


@dataclass(frozen=True)
class ToolCallReply:
    tool_name: str
    arguments: Mapping[str, object]
    call_id: str | None = None


@dataclass(frozen=True)
class ActionChoosingReply:
    """``cut_off_while_reasoning`` は、考えを有効にした呼び出しが出力の上限で打ち切られたこと。"""

    tool_call: ToolCallReply | None
    cut_off_while_reasoning: bool = False


class ActionChoosingCompletion(ABC):
    @abstractmethod
    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        """呼び出しに失敗したら例外を投げる。"""


@dataclass(frozen=True)
class LlmExchange:
    messages: tuple[dict[str, str], ...]
    tools: tuple[dict[str, Any], ...]
    replies: tuple[ActionChoosingReply, ...]


@dataclass(frozen=True, kw_only=True)
class ChooseActionCommand:
    """``now`` は世界の今の時刻。選べなかったことを覚えるときに使う。"""

    being_id: BeingId
    orientation: Orientation
    being_tools: OfferedBeingTools
    imposed_goal: str | None
    scene: Scene
    closing: Closing
    recent_events_preamble: str
    choices: ActionChoices
    now: ObservedTime


@dataclass(frozen=True)
class ActionPrompt:
    command: ChooseActionCommand
    tools: ActionTools
    messages: tuple[dict[str, str], ...]
    definitions: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class ActionThought:
    prompt: ActionPrompt
    exchange: LlmExchange


@dataclass(frozen=True)
class ActionChosen:
    move: AgentMove
    exchange: LlmExchange
    name_rechoices: tuple[NameRechoice, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class TurnSpentRecalling:
    """思い出すツールを選んだ。世界には行為を渡さない。"""

    move: AgentMove
    exchange: LlmExchange


@dataclass(frozen=True)
class TurnSpentRevisingIndex:
    """目次を直すツールを選んだ。世界には行為を渡さない。"""

    move: AgentMove
    exchange: LlmExchange
    revision: EpisodeIndexRevisionOutcome


@dataclass(frozen=True)
class ActionNotChosen:
    """``requested_tool`` は出していないツールの名前。ツールを 1 つも呼ばなかったときは None。"""

    requested_tool: str | None
    suggestion: str | None
    exchange: LlmExchange


class UnofferedToolsReceiver(Protocol):
    def receive(self, tool_name: str) -> None: ...


@final
class _UnofferedToolsNotCounted:
    def receive(self, tool_name: str) -> None:
        pass


UNOFFERED_TOOLS_NOT_COUNTED: UnofferedToolsReceiver = _UnofferedToolsNotCounted()


@dataclass(frozen=True)
class _RangeParts:
    """1 つの範囲の中で使う部品。範囲のリポジトリから、範囲ごとに組み立てる。"""

    session: BeingSession
    recall_episodes: RecallEpisodes
    revise_episode_index: ReviseEpisodeIndex
    write_memos: WriteMemos
    remember_visited_place: RememberVisitedPlace

    @property
    def short_term_memories(self) -> ShortTermMemoryRepository:
        return self.session.short_term_memories()


class ChooseAction:
    """世界に渡した行動の返事は、世界が返したあとに ``ReceiveActionTaken`` で残す。

    プロンプトを組むのと、選んだ 1 手を記憶に残すのは、それぞれ 1 つの範囲にする。LLM を呼ぶあいだは範囲を開かない。
    """

    def __init__(
        self,
        *,
        scope: BeingScope,
        completion: ActionChoosingCompletion,
        episode_index_limit: int,
        recall_limit: int,
        rechoose_name: RechooseName | None = None,
        writing_in_background: MemoryWritingInBackground | None = None,
        unoffered_tools: UnofferedToolsReceiver = UNOFFERED_TOOLS_NOT_COUNTED,
    ) -> None:
        self._scope = scope
        self._unoffered_tools = unoffered_tools
        self._completion = completion
        self._episode_index_limit = episode_index_limit
        self._recall_limit = recall_limit
        self._rechoose_name = rechoose_name
        self._writing_in_background = writing_in_background

    def _working_memory(self, session: BeingSession) -> CurrentWorkingMemory:
        return CurrentWorkingMemory(
            beings=session.beings(),
            short_term_memories=session.short_term_memories(),
            acquaintances=session.acquaintances(),
            episodes=session.episodes(),
            memo_books=session.memo_books(),
            visited_places=session.visited_places(),
            episode_index_limit=self._episode_index_limit,
        )

    def _parts(self, session: BeingSession) -> _RangeParts:
        episodes = session.episodes()
        return _RangeParts(
            session=session,
            recall_episodes=RecallEpisodes(episodes=episodes, recall_limit=self._recall_limit),
            revise_episode_index=ReviseEpisodeIndex(episodes=episodes),
            write_memos=WriteMemos(memo_books=session.memo_books(), episodes=episodes),
            remember_visited_place=RememberVisitedPlace(visited_places=session.visited_places()),
        )

    def execute(self, command: ChooseActionCommand) -> ChoiceOutcome:
        return self.settle(self.think(self.prompt(command)))

    def prompt(self, command: ChooseActionCommand) -> ActionPrompt:
        if self._writing_in_background is not None:
            self._writing_in_background.take_in_finished(command.being_id)
        return self._scope.run(lambda session: self._prompt(self._working_memory(session), command))

    def _prompt(self, working_memory: CurrentWorkingMemory, command: ChooseActionCommand) -> ActionPrompt:
        tools = ActionTools(
            command.choices,
            command.being_tools,
            name_for,
            recall_limit=self._recall_limit,
            seen_in_scene=_people_in(command.scene),
        )
        scene = Scene(
            descriptions=(
                *(_named_by(tools, d) for d in command.scene.descriptions),
                *_present(tools.candidate_table()),
            ),
            notices=tuple(_named_by(tools, d) for d in command.scene.notices),
            here=None if command.scene.here is None else _here_named_by(tools, command.scene.here),
        )
        memory = working_memory.of(
            command.being_id,
            # 人柄は人ごとに違うので、全員に同じ案内の後ろに置き、案内をプレフィックスのキャッシュに載せる。
            orientation=Orientation((*command.orientation.descriptions, working_memory.persona(command.being_id))),
            being_tools=command.being_tools,
            imposed_goal=command.imposed_goal,
            scene=scene,
            closing=command.closing,
            recent_events_preamble=command.recent_events_preamble,
        )
        messages = [
            {"role": "system", "content": system_prompt_text(memory)},
            {"role": "user", "content": message_text(memory)},
        ]
        return ActionPrompt(command=command, tools=tools, messages=tuple(messages), definitions=tools.definitions())

    def think(self, prompt: ActionPrompt) -> ActionThought:
        """LLM を呼ぶだけで、記憶には読みも書きもしない。"""
        replies = self._replies(list(prompt.messages), list(prompt.definitions))
        return ActionThought(
            prompt=prompt,
            exchange=LlmExchange(messages=prompt.messages, tools=prompt.definitions, replies=replies),
        )

    def settle(self, thought: ActionThought) -> ChoiceOutcome:
        exchange = thought.exchange
        call = exchange.replies[-1].tool_call
        if call is None:
            return ActionNotChosen(requested_tool=None, suggestion=None, exchange=exchange)
        command = thought.prompt.command
        # 名前の照合は LLM を呼ぶことがあり、記憶を読まないので、範囲を開く前に済ませる
        matched = (
            None
            if call.tool_name in (command.being_tools.episode_index_revision, command.being_tools.episode_recall)
            else self._names_matched(call, command, thought.prompt.tools)
        )
        outcome = self._scope.run(lambda session: self._settle(self._parts(session), thought, call, matched))
        # 範囲が巻き戻ると選択の失敗として数えるので、選べなかった数には確定してから入れる
        if matched is not None and not thought.prompt.tools.offers(call.tool_name):
            self._unoffered_tools.receive(call.tool_name)
        return outcome

    def _settle(
        self, parts: _RangeParts, thought: ActionThought, call: ToolCallReply, matched: NamesMatched | None
    ) -> ChoiceOutcome:
        command = thought.prompt.command
        outcome = self._outcome_of(parts, call, thought.prompt.tools, command, thought.exchange, matched)
        if command.scene.here is not None:
            parts.remember_visited_place.execute(
                RememberVisitedPlaceCommand(
                    being_id=command.being_id,
                    environment_name=parts.session.beings().get(command.being_id).current_environment_name(),
                    place=command.scene.here.place,
                )
            )
        return outcome

    def _replies(
        self, messages: list[dict[str, str]], definitions: list[dict[str, Any]]
    ) -> tuple[ActionChoosingReply, ...]:
        # 考えを止めて同じメッセージを送り直せば、キャッシュを崩さずに行動を返させられる。途中までの考えは、
        # 同じ所を回っていることが多く迷いを持ち込むので添えない (design_decisions D1924)。
        first = self._completion.choose_action(messages, definitions, reasoning_off=False)
        if first.tool_call is not None or not first.cut_off_while_reasoning:
            return (first,)
        return (first, self._completion.choose_action(messages, definitions, reasoning_off=True))

    def _outcome_of(
        self,
        parts: _RangeParts,
        call: ToolCallReply,
        tools: ActionTools,
        command: ChooseActionCommand,
        exchange: LlmExchange,
        matched: NamesMatched | None,
    ) -> ChoiceOutcome:
        turn = _Turn(
            parts=parts,
            being_id=command.being_id,
            number=parts.session.memory_turns().current_turn(command.being_id) + 1,
            call_id=call.call_id or f"call_{uuid4().hex}",
            call=call,
            command=command,
            exchange=exchange,
        )
        # 2 つに同じ名前を出されたら、前の実装と同じく思い出す方を採る。辞書は後に書いた方が残る。
        routes: dict[str | None, Callable[[_Turn], ChoiceOutcome]] = {
            command.being_tools.episode_index_revision: self._revise,
            command.being_tools.episode_recall: self._recall,
        }
        route = routes.get(call.tool_name)
        if route is not None:
            return route(turn)
        assert matched is not None
        return self._act_on_world(turn, tools, matched)

    def _recall(self, turn: _Turn) -> TurnSpentRecalling:
        recalled = turn.parts.recall_episodes.execute(
            RecallEpisodesCommand(being_id=turn.being_id, arguments=turn.call.arguments, turn=turn.number)
        )
        move = turn.own_tool_move()
        self._act(
            turn,
            move,
            call_text=recall_call_text(turn.call.tool_name, turn.call.arguments),
            taken=turn.own_tool_taken(accepted=recalled.succeeded),
            noticed=own_action_noticed(recalled.body, turn.command.now),
        )
        return TurnSpentRecalling(move=move, exchange=turn.exchange)

    def _revise(self, turn: _Turn) -> TurnSpentRevisingIndex:
        revised = turn.parts.revise_episode_index.execute(
            ReviseEpisodeIndexCommand(being_id=turn.being_id, arguments=turn.call.arguments, turn=turn.number)
        )
        move = turn.own_tool_move()
        self._act(
            turn,
            move,
            call_text=index_revision_call_text(turn.call.tool_name, turn.call.arguments),
            taken=turn.own_tool_taken(accepted=revised.succeeded),
            noticed=own_action_noticed(revised.body, turn.command.now),
        )
        return TurnSpentRevisingIndex(move=move, exchange=turn.exchange, revision=revised.revision)

    def _act_on_world(self, turn: _Turn, tools: ActionTools, matched: NamesMatched) -> ActionChosen | ActionNotChosen:
        call = turn.call
        move = tools.move_from(call_id=turn.call_id, tool_name=call.tool_name, arguments=matched.arguments)
        if move is None:
            failure = unsupported_tool_failure(
                requested=call.tool_name,
                valid_tools=tools.tool_names(),
                call_id=turn.call_id,
                now=turn.command.now,
                action_summary=turn.action_summary(),
            )
            self._act(
                turn,
                AgentMove(call_id=turn.call_id, tool_name=call.tool_name, arguments={}),
                taken=failure.taken,
                noticed=failure.noticed,
            )
            return ActionNotChosen(requested_tool=call.tool_name, suggestion=failure.suggestion, exchange=turn.exchange)
        # 試みより先に書く。試みを残してから書けずに止まると、世界に渡らない試みが結果を待ち続ける。
        # 行動が世界に断られても、書いたことは本人がしたことなので残る。
        memo_rejections = self._write_memo(turn)
        self._act(
            turn,
            move,
            memo_rejections=memo_rejections,
            call_text=tools.call_text(call.tool_name, matched.arguments),
        )
        return ActionChosen(
            move=move,
            exchange=turn.exchange,
            name_rechoices=matched.rechoices,
            warnings=tools.details_warnings(call.tool_name, call.arguments),
        )

    def _names_matched(self, call: ToolCallReply, command: ChooseActionCommand, tools: ActionTools) -> NamesMatched:
        if self._rechoose_name is None:
            return NamesMatched(
                arguments=tools.with_names_matched(call.tool_name, call.arguments, lambda *_: None), rechoices=()
            )
        name = command.being_tools.inner_thought
        thought = call.arguments.get(name) if name else None
        return self._rechoose_name.match_names(
            tools,
            tool_name=call.tool_name,
            arguments=call.arguments,
            inner_thought=thought if isinstance(thought, str) else None,
        )

    def _write_memo(self, turn: _Turn) -> tuple[str, ...]:
        memo = turn.command.being_tools.memo
        if memo is None or memo not in turn.call.arguments:
            return ()
        written = turn.parts.write_memos.execute(
            WriteMemosCommand(
                being_id=turn.being_id,
                memo=turn.call.arguments[memo],
                episode_source_offered=turn.command.being_tools.episode_index_shown,
                known_source_offered=turn.command.being_tools.memo_known_source_offered,
                turn=turn.number,
                environment_name=turn.parts.session.beings().get(turn.being_id).current_environment_name(),
            )
        )
        return memo_notice_lines(written)

    def _act(
        self,
        turn: _Turn,
        move: AgentMove,
        *,
        taken: ActionTaken | None = None,
        noticed: Observation | None = None,
        memo_rejections: tuple[str, ...] = (),
        call_text: str | None = None,
    ) -> None:
        # 保存が済んでから時計を進める。古い世界のインメモリは巻き戻さないので、先に進めると保存に失敗したときに番号が飛ぶ
        memory = turn.parts.short_term_memories.get(turn.being_id)
        memory.act(move, current_turn=turn.number, memo_rejections=memo_rejections, call_text=call_text)
        if taken is not None:
            memory.receive_response(AttemptTaken(taken), current_turn=turn.number)
        if noticed is not None:
            memory.perceive(noticed, current_turn=turn.number)
        turn.parts.short_term_memories.save(memory)
        turn.parts.session.memory_turns().advance_turn(turn.being_id)


def _present(description: Description | None) -> tuple[Description, ...]:
    return () if description is None else (description,)


ChoiceOutcome = ActionChosen | TurnSpentRecalling | TurnSpentRevisingIndex | ActionNotChosen


@dataclass(frozen=True, kw_only=True)
class _Turn:
    parts: _RangeParts
    being_id: BeingId
    number: int
    call_id: str
    call: ToolCallReply
    command: ChooseActionCommand
    exchange: LlmExchange

    def own_tool_move(self) -> AgentMove:
        return AgentMove(
            call_id=self.call_id, tool_name=self.call.tool_name, arguments=FrozenJsonObject(self.call.arguments)
        )

    def own_tool_taken(self, *, accepted: bool) -> ActionTaken:
        return ActionTaken(
            call_id=self.call_id, action_summary=self.action_summary(), accepted=accepted, time=self.command.now
        )

    def action_summary(self) -> str:
        tools = self.command.being_tools
        return own_tool_summary(self.call.tool_name, self.call.arguments, hidden=(tools.inner_thought, tools.memo))


def _people_in(scene: Scene) -> tuple[PersonInText, ...]:
    texts = (
        *(d.text for d in scene.descriptions),
        *(() if scene.here is None else (scene.here.text,)),
    )
    return tuple(
        person
        for text in texts
        if isinstance(text, TextWithPeople)
        for person in text.people.values()
        if isinstance(person, PersonInText)
    )


def _named_by(tools: ActionTools, description: Description) -> Description:
    text = description.text
    if not isinstance(text, TextWithPeople):
        return description
    return Description(heading=description.heading, text=tools.text_naming_people(text))


def _here_named_by(tools: ActionTools, here: Here) -> Here:
    text = here.text if not isinstance(here.text, TextWithPeople) else tools.text_naming_people(here.text)
    return Here(place=here.place, heading=here.heading, text=text)


__all__ = [
    "ActionChosen",
    "ActionChoosingCompletion",
    "ActionChoosingReply",
    "ActionNotChosen",
    "ActionPrompt",
    "ActionThought",
    "ChooseAction",
    "ChooseActionCommand",
    "LlmExchange",
    "ToolCallReply",
    "TurnSpentRecalling",
    "TurnSpentRevisingIndex",
]
