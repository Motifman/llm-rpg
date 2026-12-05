"""Being の短期記憶。直近の出来事と、それより前の流れをつなぐいきさつ (#1824)。

出来事は環境との契約の型 (観測と 1 手) で持ち、ゲームの型を持たない。
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Final, Protocol, TypeVar, final

from ai_rpg_world.being.contract import (
    ActionTaken,
    AgentMove,
    ContractViolation,
    Observation,
    ObservedTime,
    OccurrenceOrder,
    OwnAction,
    TextWithPeople,
)
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.turns_written_in_episodes import TurnSpan, TurnsWrittenInEpisodes
from ai_rpg_world.domain.being.exception.being_exceptions import (
    ShortTermMemoryStaleBackstoryException,
    ShortTermMemoryUnpairedResultException,
    ShortTermMemoryValidationException,
)
from ai_rpg_world.eventing import AggregateRoot, DomainEvent, new_event_stamp

if TYPE_CHECKING:
    from ai_rpg_world.being.domain.old_world_preformatted_line import OldWorldPreformattedLine

RECENT_TURNS: Final = 20
FOLD_TURNS: Final = 10
BACKSTORY_GENERATIONS: Final = 3
# いきさつを待ち始めてからこのターン数経っても届かなければ、遅れていることを知らせる。
# 上限 (FORCED_FOLD_TURNS) まで待つ間に 1 回知らせられる長さ (design_decisions D1824-11)。
BACKSTORY_OVERDUE_TURNS: Final = 10
# 直近の範囲がここまで伸びたら、いきさつを待たずに古いターンを外す (外す数の 2 回分を待つ)。
FORCED_FOLD_TURNS: Final = RECENT_TURNS + 2 * FOLD_TURNS

_T_co = TypeVar("_T_co", covariant=True)


def _require_turn(value: object, field_name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ShortTermMemoryValidationException(f"{field_name} must be int >= 0 (got {value!r})")
    return value


def _require_text(value: object, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ShortTermMemoryValidationException(f"{field_name} must be non-blank str")


def _require_people_named(observation: Observation) -> None:
    # 人の穴が残ったまま覚えると、プロンプトに出すときと snapshot に書くときに初めて落ち、どの観測かを追えない。
    try:
        observation.body_without_people()
    except ContractViolation as violation:
        raise ShortTermMemoryValidationException(str(violation)) from violation


def _require_order(value: object) -> None:
    if value is not None and not isinstance(value, OccurrenceOrder):
        raise ShortTermMemoryValidationException("order must be OccurrenceOrder or None")


class ExperienceReader(Protocol[_T_co]):
    """出来事を種類ごとに読む側。文を作る側や保存の側が、出来事の型を見分けずに済む。"""

    def perceived(self, perception: Perception) -> _T_co: ...

    def attempted(self, attempt: Attempt, taken: ActionTaken) -> _T_co: ...

    def attempted_without_response(self, attempt: Attempt) -> _T_co: ...

    def attempted_in_old_world(self, attempt: Attempt, line: OldWorldPreformattedLine) -> _T_co: ...

    def lapsed(self, lapse: Lapse) -> _T_co: ...


class Experience(ABC):
    """短期記憶に残る出来事。``turn`` は、その出来事を見る、または起こした 1 手の番号 (design_decisions D1824-5)。"""

    turn: int

    @property
    @abstractmethod
    def order(self) -> OccurrenceOrder | None: ...

    @abstractmethod
    def show_to(self, reader: ExperienceReader[_T_co]) -> _T_co: ...

    def is_repeated_by(self, perception: Perception) -> bool:
        return False


@dataclass(frozen=True, kw_only=True)
class Perception(Experience):
    """届いた観測。自分の行為について本人が知ったことも、観測としてここに入る。"""

    turn: int
    observation: Observation

    def __post_init__(self) -> None:
        _require_turn(self.turn, "turn")
        if not isinstance(self.observation, Observation):
            raise ShortTermMemoryValidationException("observation must be Observation")
        _require_people_named(self.observation)

    @property
    def order(self) -> OccurrenceOrder | None:
        return self.observation.order

    def show_to(self, reader: ExperienceReader[_T_co]) -> _T_co:
        return reader.perceived(self)

    def is_repeated_by(self, perception: Perception) -> bool:
        # 時刻は分までしか持たないので、同じ分に同じ文が 2 度本当に起きても 1 つに数える
        return (
            perception.turn == self.turn
            and perception.observation.time == self.observation.time
            and perception.observation.order == self.observation.order
            and perception.observation.body == self.observation.body
        )


class AttemptResponse(ABC):
    """Being が選んだ 1 手に、環境か Being の記憶が返した、その 1 手をどう行ったか。"""

    @property
    @abstractmethod
    def order(self) -> OccurrenceOrder | None: ...

    @abstractmethod
    def answers(self, call_id: str) -> bool:
        """呼び出しの ID が ``call_id`` の 1 手に答えたか。"""

    def fits(self, call_id: str) -> bool:
        """呼び出しの ID が ``call_id`` の 1 手の返事として持てるか。"""
        return self.answers(call_id)

    @abstractmethod
    def show_to(self, attempt: Attempt, reader: ExperienceReader[_T_co]) -> _T_co: ...


@dataclass(frozen=True)
class AttemptTaken(AttemptResponse):
    taken: ActionTaken

    def __post_init__(self) -> None:
        if not isinstance(self.taken, ActionTaken):
            raise ShortTermMemoryValidationException("taken must be ActionTaken")
        if isinstance(self.taken.action_summary, TextWithPeople):
            raise ShortTermMemoryValidationException("an action summary must have its people named before it is kept")

    @property
    def order(self) -> OccurrenceOrder | None:
        return self.taken.order

    def answers(self, call_id: str) -> bool:
        return self.taken.call_id == call_id

    def show_to(self, attempt: Attempt, reader: ExperienceReader[_T_co]) -> _T_co:
        return reader.attempted(attempt, self.taken)


@dataclass(frozen=True)
class AttemptNotAnsweredYet(AttemptResponse):
    """返事を待っている間と、来ないまま次の 1 手を選んだとき。どの 1 手にも答えていない。"""

    @property
    def order(self) -> OccurrenceOrder | None:
        return None

    def answers(self, call_id: str) -> bool:
        return False

    def fits(self, call_id: str) -> bool:
        return True

    def show_to(self, attempt: Attempt, reader: ExperienceReader[_T_co]) -> _T_co:
        return reader.attempted_without_response(attempt)


@dataclass(frozen=True, kw_only=True)
class Attempt(Experience):
    """Being が選んだ 1 手と、その返事。

    ``memo_rejections`` は、行動と一緒に書いたメモの操作のうち、書けなかったものと出どころを捨てて書いたものの知らせ。``call_text`` は、Being が選んだ
    時点の呼び方で書いた呼び出しの文。どちらも Being が選んだときに決まり、返事を受け取っても変わらない。
    """

    turn: int
    move: AgentMove
    response: AttemptResponse = AttemptNotAnsweredYet()
    memo_rejections: tuple[str, ...] = ()
    call_text: str | None = None

    def __post_init__(self) -> None:
        _require_turn(self.turn, "turn")
        if not isinstance(self.move, AgentMove):
            raise ShortTermMemoryValidationException("move must be AgentMove")
        if not isinstance(self.memo_rejections, tuple):
            raise ShortTermMemoryValidationException("memo_rejections must be a tuple")
        for rejection in self.memo_rejections:
            _require_text(rejection, "memo_rejections")
        if self.call_text is not None:
            _require_text(self.call_text, "call_text")
        if not isinstance(self.response, AttemptResponse):
            raise ShortTermMemoryValidationException("response must be AttemptResponse")
        if not self.response.fits(self.move.call_id):
            raise ShortTermMemoryValidationException(f"{self.response!r} does not answer move {self.move.call_id!r}")

    @property
    def order(self) -> OccurrenceOrder | None:
        return self.response.order

    def is_answered(self) -> bool:
        return self.response.answers(self.move.call_id)

    def answered_by(self, response: AttemptResponse, *, turn: int) -> Attempt:
        if not response.answers(self.move.call_id):
            raise ShortTermMemoryUnpairedResultException(
                f"{response!r} does not answer the awaiting move {self.move.call_id!r}"
            )
        return replace(self, turn=turn, response=response)

    def show_to(self, reader: ExperienceReader[_T_co]) -> _T_co:
        return self.response.show_to(self, reader)


@dataclass(frozen=True, kw_only=True)
class Lapse(Experience):
    """1 手を出せなかったこと (迷った、LLM の呼び出しが失敗した、道具を選ばず文章を返した)。"""

    turn: int
    body: str
    time: ObservedTime
    order: OccurrenceOrder | None = None

    def __post_init__(self) -> None:
        _require_turn(self.turn, "turn")
        _require_text(self.body, "body")
        if not isinstance(self.time, ObservedTime):
            raise ShortTermMemoryValidationException("time must be ObservedTime")
        _require_order(self.order)

    def show_to(self, reader: ExperienceReader[_T_co]) -> _T_co:
        return reader.lapsed(self)


@dataclass(frozen=True, kw_only=True)
class Backstory:
    """ここまでのいきさつ。出来事そのものはエピソードが持ち、いきさつはその間の流れと気分を持つ (#1824)。

    ``until_turn`` は、まとめた出来事の範囲の終わりのターン。
    """

    flow: str
    mood: str
    written_turn: int
    until_turn: int

    def __post_init__(self) -> None:
        if not isinstance(self.flow, str) or not self.flow.strip():
            raise ShortTermMemoryValidationException("flow must be non-blank str")
        if not isinstance(self.mood, str):
            raise ShortTermMemoryValidationException("mood must be str")
        _require_turn(self.written_turn, "written_turn")
        _require_turn(self.until_turn, "until_turn")


@dataclass(frozen=True, kw_only=True)
class AwaitedBackstory:
    """届くのを待っている、``until_turn`` までの出来事をまとめたいきさつ。

    ``since_turn`` は今の待ちを始めたターン (範囲が埋まったとき、または遅れを知らせたとき)。
    """

    until_turn: int
    since_turn: int

    def __post_init__(self) -> None:
        _require_turn(self.until_turn, "until_turn")
        _require_turn(self.since_turn, "since_turn")


@dataclass(frozen=True, kw_only=True)
class ShortTermMemoryEvent(DomainEvent):
    """短期記憶の集約がためるイベント。"""

    being_id: BeingId


@dataclass(frozen=True, kw_only=True)
class _RangeToSummarize(ShortTermMemoryEvent):
    """``until_turn`` までの出来事を、いきさつにまとめたい範囲として持つイベントの共通の欄。

    ``experiences`` は ``recent()`` と同じ順。``backstories`` はそのとき持っていたいきさつ。
    """

    turn: int
    until_turn: int
    experiences: tuple[Experience, ...]
    backstories: tuple[Backstory, ...]
    written_in_episodes_until: int | None = None
    range_from: int = 1

    @property
    def latest_backstory(self) -> Backstory | None:
        """新しいいきさつが続きを書く、いま持っているいちばん新しいいきさつ。"""
        return self.backstories[-1] if self.backstories else None

    @property
    def experiences_to_write_in_episodes(self) -> tuple[Experience, ...]:
        """離れたときにエピソードに書いた出来事は除く。いきさつには、自分が続いて生きていることを保つため全部渡す。"""
        return _after_written(self.experiences, self.written_in_episodes_until)

    @property
    def span_to_write_in_episodes(self) -> TurnSpan:
        """範囲の始まりから数える。出来事の無いターンで始めると、隣の範囲と離れて、書いた範囲がまとまらない。"""
        first = max(self.range_from, (self.written_in_episodes_until or 0) + 1)
        return TurnSpan(first_turn=min(first, self.until_turn), until_turn=self.until_turn)


@dataclass(frozen=True, kw_only=True)
class ShortTermMemoryRangeFilledEvent(_RangeToSummarize):
    """直近の範囲が ``RECENT_TURNS`` に届いた。古い ``until_turn`` までの出来事は、いきさつが届くまで外さない。"""


@dataclass(frozen=True, kw_only=True)
class ShortTermMemoryBackstoryOverdueEvent(_RangeToSummarize):
    """待っているいきさつが、待ち始めてから ``BACKSTORY_OVERDUE_TURNS`` 経っても届かない。範囲は変わらない。"""


@dataclass(frozen=True, kw_only=True)
class ShortTermMemoryOldestTurnsDroppedEvent(ShortTermMemoryEvent):
    """直近の範囲が ``FORCED_FOLD_TURNS`` に届いたので、いきさつを待たずに ``until_turn`` までの出来事を外した。``dropped`` は ``recent()`` と同じ順。"""

    turn: int
    until_turn: int
    dropped: tuple[Experience, ...]


@dataclass(frozen=True, kw_only=True)
class ShortTermMemoryBackstoryAddedEvent(ShortTermMemoryEvent):
    """いきさつが入り、まとめた範囲までの出来事を外した。``dropped`` は ``recent()`` と同じ順で、上限で先に外していれば空。

    ``truncated`` は、書いたときに上限を超えて切り詰めた項目と切り詰める前の長さ。いきさつ自体は持たない。
    """

    backstory: Backstory
    dropped: tuple[Experience, ...]
    truncated: Mapping[str, int] = field(default_factory=dict)


@final
@dataclass(frozen=True, kw_only=True)
class ShortTermMemoryMemento:
    being_id: BeingId
    experiences: tuple[Experience, ...]
    backstories: tuple[Backstory, ...]
    recent_from: int
    awaiting: Attempt | None
    awaited_backstory: AwaitedBackstory | None
    written_in_episodes: TurnsWrittenInEpisodes


class ShortTermMemory(AggregateRoot[ShortTermMemoryEvent]):
    """Being ごとに 1 つある、直近の出来事といきさつを持つ集約 (design_decisions D1824-9)。

    操作は中身を書き換え、値を返さない。決まりに反する操作は例外を投げ、中身もためたイベントも変えない。
    ``recent_from`` は直近の範囲の始まりのターン。``awaiting`` は返事を待っている 1 手。
    ``awaited_backstory`` は、届くのを待っているいきさつ。
    """

    def __init__(
        self,
        being_id: BeingId,
        *,
        experiences: tuple[Experience, ...] = (),
        backstories: tuple[Backstory, ...] = (),
        recent_from: int = 1,
        awaiting: Attempt | None = None,
        awaited_backstory: AwaitedBackstory | None = None,
        written_in_episodes: TurnsWrittenInEpisodes | None = None,
    ) -> None:
        if not isinstance(being_id, BeingId):
            raise ShortTermMemoryValidationException("being_id must be BeingId")
        super().__init__()
        self._being_id = being_id
        self._become(experiences, backstories, recent_from, awaiting, awaited_backstory)
        if written_in_episodes is None:
            written_in_episodes = TurnsWrittenInEpisodes()
        if not isinstance(written_in_episodes, TurnsWrittenInEpisodes):
            raise ShortTermMemoryValidationException("written_in_episodes must be TurnsWrittenInEpisodes")
        self._written_in_episodes = written_in_episodes

    @classmethod
    def empty(cls, being_id: BeingId) -> ShortTermMemory:
        return cls(being_id)

    @classmethod
    def from_memento(cls, memento: ShortTermMemoryMemento) -> ShortTermMemory:
        return cls(
            memento.being_id,
            experiences=memento.experiences,
            backstories=memento.backstories,
            recent_from=memento.recent_from,
            awaiting=memento.awaiting,
            awaited_backstory=memento.awaited_backstory,
            written_in_episodes=memento.written_in_episodes,
        )

    def memento(self) -> ShortTermMemoryMemento:
        return ShortTermMemoryMemento(
            being_id=self._being_id,
            experiences=self._experiences,
            backstories=self._backstories,
            recent_from=self._recent_from,
            awaiting=self._awaiting,
            awaited_backstory=self._awaited,
            written_in_episodes=self._written_in_episodes,
        )

    @property
    def being_id(self) -> BeingId:
        return self._being_id

    @property
    def experiences(self) -> tuple[Experience, ...]:
        """覚えた順 (ターンの順) の出来事。プロンプトに出す順は ``recent()``。"""
        return self._experiences

    @property
    def backstories(self) -> tuple[Backstory, ...]:
        return self._backstories

    @property
    def recent_from(self) -> int:
        return self._recent_from

    @property
    def awaiting(self) -> Attempt | None:
        return self._awaiting

    @property
    def awaited_backstory(self) -> AwaitedBackstory | None:
        return self._awaited

    @property
    def written_in_episodes(self) -> TurnsWrittenInEpisodes:
        return self._written_in_episodes

    @property
    def written_in_episodes_until(self) -> int | None:
        return self._written_in_episodes.until_turn

    def is_empty(self) -> bool:
        return (
            not self._experiences
            and not self._backstories
            and self._recent_from == 1
            and self._awaiting is None
            and self._awaited is None
            and self._written_in_episodes.is_empty()
        )

    def perceive(self, observation: Observation, *, current_turn: int) -> None:
        """観測は 1 手を選ぶ前に届き、次の 1 手がそれを見る。

        自分の行為について本人が知ったことは、答えのあった 1 手と同じターンに入れる。いきさつに畳むとき、行動と
        それについて知ったことが別々の範囲に分かれないようにするため。
        """
        current = _require_turn(current_turn, "current_turn")
        own = isinstance(observation.route, OwnAction) and current >= self._recent_from
        perception = Perception(turn=current if own else current + 1, observation=observation)
        if any(experience.is_repeated_by(perception) for experience in self._experiences):
            return
        self._become(self._with(perception), self._backstories, self._recent_from, self._awaiting, self._awaited)

    def act(
        self,
        move: AgentMove,
        *,
        current_turn: int,
        memo_rejections: tuple[str, ...] = (),
        call_text: str | None = None,
    ) -> None:
        """前の 1 手の返事がまだ来ていなければ、前の 1 手を返事の無い試みとして残す。"""
        attempt = Attempt(
            turn=_require_turn(current_turn, "current_turn"),
            move=move,
            memo_rejections=memo_rejections,
            call_text=call_text,
        )
        experiences = self._experiences if self._awaiting is None else self._with(self._awaiting)
        self._become(experiences, self._backstories, self._recent_from, attempt, self._awaited)

    def receive_response(self, response: AttemptResponse, *, current_turn: int) -> None:
        if self._awaiting is None:
            raise ShortTermMemoryUnpairedResultException(f"no move is awaiting {response!r}")
        attempt = self._awaiting.answered_by(response, turn=_require_turn(current_turn, "current_turn"))
        self._become(self._with(attempt), self._backstories, self._recent_from, None, self._awaited)

    def lapse(
        self,
        *,
        body: str,
        time: ObservedTime,
        current_turn: int,
        order: OccurrenceOrder | None = None,
    ) -> None:
        lapse = Lapse(turn=_require_turn(current_turn, "current_turn"), body=body, time=time, order=order)
        self._become(self._with(lapse), self._backstories, self._recent_from, self._awaiting, self._awaited)

    def recent(self) -> tuple[Experience, ...]:
        """ターンの順に、同じ環境が続く間は起きた順に並べる。起きた順を持たない出来事は動かさない。"""
        return _in_recent_order(self._experiences)

    def unsummarized(self) -> tuple[Experience, ...]:
        """まだエピソードに書いていない出来事。``recent()`` と同じ順。返事を待っている 1 手も、返事の無い試みとして含める。

        範囲が埋まって裏で書いている途中の範囲も含める。裏の書き起こしが終わらないまま離れても、その範囲が抜け落ちないように。
        """
        held = self._experiences if self._awaiting is None else self._with(self._awaiting)
        return _in_recent_order(_after_written(held, self.written_in_episodes_until))

    def has_written_in_episodes(self, span: TurnSpan) -> bool:
        return self._written_in_episodes.overlaps(span)

    def span_of_unsummarized(self) -> TurnSpan | None:
        """まだ書いていない出来事を書いたときに、書いたことになる範囲。最後のターンは、最後の 1 手のあとに届いた観測
        (次のターンに入っている) まで含める。離れるときのターンで区切ると、それが残って次に離れたときにもう一度書く。
        いきさつに畳まれて外れた範囲は含めない。その範囲のエピソードは、裏でまだ書いているかもしれない (design_decisions D2417)。
        """
        if not self.unsummarized():
            return None
        held = self._experiences if self._awaiting is None else self._with(self._awaiting)
        first = max(self._recent_from, (self.written_in_episodes_until or 0) + 1)
        return TurnSpan(first_turn=first, until_turn=held[-1].turn)

    def mark_written_in_episodes(self, span: TurnSpan) -> None:
        if not isinstance(span, TurnSpan):
            raise ShortTermMemoryValidationException("span must be TurnSpan")
        self._written_in_episodes = self._written_in_episodes.with_span(span)

    def end_turn(self, *, turn: int) -> None:
        """ターンの終わりに、直近の範囲の大きさを見る (design_decisions D1824-11、D1824-17)。

        範囲は ``recent_from`` から今のターンまでで、出来事の無いターンも 1 つと数える。

        - ``FORCED_FOLD_TURNS`` に届いたら、いきさつを待たずに古い ``FOLD_TURNS`` ターン分を外し、
          ``ShortTermMemoryOldestTurnsDroppedEvent`` をためる
        - いきさつを待っておらず ``RECENT_TURNS`` に届いたら、古い ``FOLD_TURNS`` ターン分のいきさつを待ち始め、
          ``ShortTermMemoryRangeFilledEvent`` をためる。出来事はまだ外さない
        - 待ち始めてから ``BACKSTORY_OVERDUE_TURNS`` 経っても届かなければ、待ち始めたターンを今のターンに進め、
          ``ShortTermMemoryBackstoryOverdueEvent`` をためる
        """
        size = _require_turn(turn, "turn") - self._recent_from + 1
        if size >= FORCED_FOLD_TURNS:
            until_turn = self._recent_from + FOLD_TURNS - 1
            dropped = self._forget_until(until_turn)
            self._add(ShortTermMemoryOldestTurnsDroppedEvent, turn=turn, until_turn=until_turn, dropped=dropped)
        if self._awaited is None:
            if size >= RECENT_TURNS:
                until_turn = self._recent_from + FOLD_TURNS - 1
                self._await(until_turn, since_turn=turn)
                self._add(
                    ShortTermMemoryRangeFilledEvent, turn=turn, until_turn=until_turn, **self._material(until_turn)
                )
            return
        if turn - self._awaited.since_turn >= BACKSTORY_OVERDUE_TURNS:
            until_turn = self._awaited.until_turn
            self._await(until_turn, since_turn=turn)
            self._add(
                ShortTermMemoryBackstoryOverdueEvent, turn=turn, until_turn=until_turn, **self._material(until_turn)
            )

    def add_backstory(self, backstory: Backstory, *, truncated: Mapping[str, int] | None = None) -> None:
        """届いたいきさつを入れ、まとめた範囲までの出来事を外す。同じか前の範囲までのいきさつは例外で断る。

        ``truncated`` (書いたときに切り詰めた項目と元の長さ) は、いきさつが入ったイベントにだけ載せる。
        """
        if not isinstance(backstory, Backstory):
            raise ShortTermMemoryValidationException("backstory must be Backstory")
        latest = self._backstories[-1].until_turn if self._backstories else None
        if latest is not None and backstory.until_turn <= latest:
            raise ShortTermMemoryStaleBackstoryException(
                f"backstory until turn {backstory.until_turn} is not later than the latest one until turn {latest}"
            )
        backstories = (*self._backstories, backstory)[-BACKSTORY_GENERATIONS:]
        awaited = self._awaited
        if awaited is not None and backstory.until_turn >= awaited.until_turn:
            awaited = None
        dropped = _in_recent_order(self._up_to(backstory.until_turn))
        experiences, recent_from, awaiting = self._after_forgetting(backstory.until_turn)
        self._become(experiences, backstories, recent_from, awaiting, awaited)
        self._add(
            ShortTermMemoryBackstoryAddedEvent, backstory=backstory, dropped=dropped, truncated=dict(truncated or {})
        )

    def _await(self, until_turn: int, *, since_turn: int) -> None:
        awaited = AwaitedBackstory(until_turn=until_turn, since_turn=since_turn)
        self._become(self._experiences, self._backstories, self._recent_from, self._awaiting, awaited)

    def _material(self, until_turn: int) -> dict[str, Any]:
        """いきさつとエピソードの材料。外す範囲の出来事と、今のいきさつと、エピソードに書いた最後のターン。"""
        return {
            "experiences": _in_recent_order(self._up_to(until_turn)),
            "backstories": self._backstories,
            "written_in_episodes_until": self.written_in_episodes_until,
            "range_from": self._recent_from,
        }

    def _up_to(self, until_turn: int) -> tuple[Experience, ...]:
        """``until_turn`` までの出来事。そのターンまでに選んだまま返事の来ない 1 手も含む。"""
        awaiting = self._awaiting
        experiences = self._experiences if awaiting is None or awaiting.turn > until_turn else self._with(awaiting)
        return tuple(e for e in experiences if e.turn <= until_turn)

    def _forget_until(self, until_turn: int) -> tuple[Experience, ...]:
        """``until_turn`` までの出来事を外す。その範囲までのいきさつを待っていたなら、範囲がもう無いので待つのをやめる。"""
        dropped = _in_recent_order(self._up_to(until_turn))
        experiences, recent_from, awaiting = self._after_forgetting(until_turn)
        awaited = self._awaited
        if awaited is not None and awaited.until_turn <= until_turn:
            awaited = None
        self._become(experiences, self._backstories, recent_from, awaiting, awaited)
        return dropped

    def _after_forgetting(self, until_turn: int) -> tuple[tuple[Experience, ...], int, Attempt | None]:
        """``until_turn`` までを外したあとの出来事、範囲の始まり、待っている 1 手。外すターンに選んだまま返事の来ない 1 手も外す。"""
        recent_from = max(self._recent_from, until_turn + 1)
        experiences, awaiting = self._experiences, self._awaiting
        if awaiting is not None and awaiting.turn < recent_from:
            experiences, awaiting = self._with(awaiting), None
        return tuple(e for e in experiences if e.turn >= recent_from), recent_from, awaiting

    def _add(self, event_type: type[ShortTermMemoryEvent], **fields: Any) -> None:
        self.add_event(
            event_type(
                **new_event_stamp(),
                being_id=self._being_id,
                **fields,
            )
        )

    def _with(self, experience: Experience) -> tuple[Experience, ...]:
        """同じ番号の出来事のあと、次の番号の出来事の前に入れる。"""
        index = sum(1 for e in self._experiences if e.turn <= experience.turn)
        return (*self._experiences[:index], experience, *self._experiences[index:])

    def _become(
        self,
        experiences: tuple[Experience, ...],
        backstories: tuple[Backstory, ...],
        recent_from: int,
        awaiting: Attempt | None,
        awaited: AwaitedBackstory | None,
    ) -> None:
        """決まりを確かめてから書き換える。決まりに反すれば何も変えずに例外を投げる。"""
        if not isinstance(experiences, tuple) or not all(isinstance(e, Experience) for e in experiences):
            raise ShortTermMemoryValidationException("experiences must be a tuple of Experience")
        if not isinstance(backstories, tuple) or not all(isinstance(b, Backstory) for b in backstories):
            raise ShortTermMemoryValidationException("backstories must be a tuple of Backstory")
        if _require_turn(recent_from, "recent_from") < 1:
            raise ShortTermMemoryValidationException("recent_from must be >= 1")
        turns = [e.turn for e in experiences]
        if turns != sorted(turns):
            raise ShortTermMemoryValidationException("experiences must be in turn order")
        if turns and turns[0] < recent_from:
            raise ShortTermMemoryValidationException("experiences must be within the recent range")
        if awaiting is not None and (not isinstance(awaiting, Attempt) or awaiting.is_answered()):
            raise ShortTermMemoryValidationException("awaiting must be an Attempt without response")
        if awaiting is not None and awaiting.turn < recent_from:
            raise ShortTermMemoryValidationException("awaiting must be within the recent range")
        if len(backstories) > BACKSTORY_GENERATIONS:
            raise ShortTermMemoryValidationException(
                f"at most {BACKSTORY_GENERATIONS} backstories, got {len(backstories)}"
            )
        until = [b.until_turn for b in backstories]
        if until != sorted(set(until)):
            raise ShortTermMemoryValidationException("backstories must cover later turns in order")
        if awaited is not None and (not isinstance(awaited, AwaitedBackstory) or awaited.until_turn < recent_from):
            raise ShortTermMemoryValidationException("the awaited backstory must cover turns within the recent range")
        self._experiences = experiences
        self._backstories = backstories
        self._recent_from = recent_from
        self._awaiting = awaiting
        self._awaited = awaited


def _after_written(experiences: tuple[Experience, ...], written_until: int | None) -> tuple[Experience, ...]:
    if written_until is None:
        return experiences
    return tuple(e for e in experiences if e.turn > written_until)


def _in_recent_order(experiences: tuple[Experience, ...]) -> tuple[Experience, ...]:
    ordered: list[Experience] = []
    run: list[Experience] = []
    for experience in experiences:
        if run and not _same_environment(run[-1], experience):
            ordered.extend(_in_occurrence_order(run))
            run = []
        run.append(experience)
    ordered.extend(_in_occurrence_order(run))
    return tuple(ordered)


def _same_environment(left: Experience, right: Experience) -> bool:
    return left.order is not None and right.order is not None and left.order.environment == right.order.environment


def _in_occurrence_order(run: list[Experience]) -> list[Experience]:
    if len(run) < 2:
        return run
    return sorted(run, key=lambda experience: experience.order)  # type: ignore[arg-type, return-value]


class ShortTermMemoryRepository(ABC):
    @abstractmethod
    def get(self, being_id: BeingId) -> ShortTermMemory:
        """まだ何も覚えていない Being には空の短期記憶を返す。返した集約を書き換えても、``save`` するまで保存先は変わらない。"""

    @abstractmethod
    def save(self, memory: ShortTermMemory) -> None:
        """保存したあとで渡した集約を書き換えても、保存先は変わらない。ためたイベントは取り出して配送器に渡す。"""

    @abstractmethod
    def replace_all_by_being(self, memory: ShortTermMemory) -> None:
        """記憶の持ち越しから戻すときに使う。空ならその Being の記録を消す。"""


__all__ = [
    "BACKSTORY_GENERATIONS",
    "BACKSTORY_OVERDUE_TURNS",
    "FOLD_TURNS",
    "FORCED_FOLD_TURNS",
    "RECENT_TURNS",
    "Attempt",
    "AttemptNotAnsweredYet",
    "AttemptResponse",
    "AttemptTaken",
    "AwaitedBackstory",
    "Backstory",
    "Experience",
    "ExperienceReader",
    "Lapse",
    "Perception",
    "ShortTermMemory",
    "ShortTermMemoryBackstoryAddedEvent",
    "ShortTermMemoryBackstoryOverdueEvent",
    "ShortTermMemoryEvent",
    "ShortTermMemoryMemento",
    "ShortTermMemoryOldestTurnsDroppedEvent",
    "ShortTermMemoryRangeFilledEvent",
    "ShortTermMemoryRepository",
]
