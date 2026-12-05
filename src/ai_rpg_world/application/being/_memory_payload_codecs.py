"""Being の memory store の VO ↔ JSON dict 変換ヘルパ。

Phase 4 Step 4-2b (Issue #470): ``BeingMemorySnapshotService`` が `BeingSnapshot`
の ``memory_payload_json`` に詰める JSON の **内部 schema を版管理する** ための
serializer 群。

各 ``_<vo>_to_dict`` / ``_dict_to_<vo>`` は 1:1 の VO ↔ dict 変換を提供する。
**Enum は ``.value``** で表現する (= JSON 標準型のみ)。
これにより snapshot JSON は他言語 / 外部ツールでも読みやすい。
"""

from __future__ import annotations

from typing import Any

from ai_rpg_world.being.contract import (
    UNKNOWN,
    ActionTaken,
    AgentMove,
    EnvironmentNotice,
    FrozenJsonObject,
    Observation,
    ObservedTime,
    OccurrenceOrder,
    OwnAction,
    OwnBodyState,
    SeenOrHeard,
    ToldOrWritten,
)
from ai_rpg_world.being.domain.acquaintance import Acquaintance, HowKnown
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode import Episode, EpisodeIndex, IndexRevision
from ai_rpg_world.being.domain.memo_book import (
    Memo,
    MemoCertainty,
    MemoKind,
    MemoProvenance,
    MemoSource,
)
from ai_rpg_world.being.domain.old_world_preformatted_line import OldWorldPreformattedLine
from ai_rpg_world.being.domain.short_term_memory import (
    Attempt,
    AttemptNotAnsweredYet,
    AttemptResponse,
    AttemptTaken,
    AwaitedBackstory,
    Backstory,
    Lapse,
    Perception,
    ShortTermMemory,
)
from ai_rpg_world.being.domain.turns_written_in_episodes import TurnSpan, TurnsWrittenInEpisodes
from ai_rpg_world.being.domain.visited_places import VisitedPlace
from ai_rpg_world.domain.common.exception import DomainException


def acquaintance_to_dict(acquaintance: Acquaintance) -> dict[str, Any]:
    return {
        "environment_name": acquaintance.environment_name,
        "name": acquaintance.name,
        "how_known": acquaintance.how_known.name,
        "known_since_turn": acquaintance.known_since_turn,
        "name_learned_turn": acquaintance.name_learned_turn,
        "relation_note": acquaintance.relation_note,
        "met_count": acquaintance.met_count,
        "first_met_turn": acquaintance.first_met_turn,
        "last_met_turn": acquaintance.last_met_turn,
    }


def dict_to_acquaintance(data: dict[str, Any]) -> Acquaintance:
    return Acquaintance(
        environment_name=data["environment_name"],
        name=data["name"],
        how_known=HowKnown[data["how_known"]],
        known_since_turn=data["known_since_turn"],
        name_learned_turn=data["name_learned_turn"],
        relation_note=data["relation_note"],
        met_count=data["met_count"],
        first_met_turn=data["first_met_turn"],
        last_met_turn=data["last_met_turn"],
    )


def _episode_index_to_dict(index: EpisodeIndex) -> dict[str, Any]:
    return {"summary": index.summary, "recall_when": index.recall_when}


def _dict_to_episode_index(data: dict[str, Any]) -> EpisodeIndex:
    return EpisodeIndex(summary=data["summary"], recall_when=data["recall_when"])


def being_episode_to_dict(episode: Episode) -> dict[str, Any]:
    return {
        "episode_id": episode.episode_id,
        "handle": episode.handle,
        "environment_name": episode.environment_name,
        "written_turn": episode.written_turn,
        "index": _episode_index_to_dict(episode.index),
        "body": episode.body,
        "recall_count": episode.recall_count,
        "last_recalled_turn": episode.last_recalled_turn,
        "index_history": [
            {
                "previous": _episode_index_to_dict(revision.previous),
                "revised_turn": revision.revised_turn,
            }
            for revision in episode.index_history
        ],
    }


def dict_to_being_episode(data: dict[str, Any], *, being_id: BeingId) -> Episode:
    """呼び名は ID から作り直さない。伸ばした呼び名が 6 文字に戻ると、前の呼び名が別の記録を指す。

    持ち主は payload に書かず、戻す先の Being の ID を使う。payload は Being ごとに 1 本なので。
    """
    try:
        return Episode(
            being_id=being_id,
            episode_id=data["episode_id"],
            handle=data["handle"],
            environment_name=data["environment_name"],
            written_turn=data["written_turn"],
            index=_dict_to_episode_index(data["index"]),
            body=data["body"],
            recall_count=data["recall_count"],
            last_recalled_turn=data["last_recalled_turn"],
            index_history=tuple(
                IndexRevision(
                    previous=_dict_to_episode_index(revision["previous"]),
                    revised_turn=revision["revised_turn"],
                )
                for revision in data["index_history"]
            ),
        )
    except DomainException as exc:
        raise ValueError(f"invalid being episode payload: {exc}") from exc


def being_memo_to_dict(memo: Memo) -> dict[str, Any]:
    provenance = memo.provenance
    return {
        "memo_id": memo.memo_id,
        "handle": memo.handle,
        "kind": memo.kind.value,
        "text": memo.text,
        "provenance": None
        if provenance is None
        else {
            "source": provenance.source.value,
            "certainty": provenance.certainty.value,
            "source_from": provenance.source_from,
        },
        "written_turn": memo.written_turn,
        "edited_turn": memo.edited_turn,
        "environment_name": memo.environment_name,
    }


def dict_to_being_memo(data: dict[str, Any]) -> Memo:
    """呼び名は ID から作り直さない (エピソードと同じ理由)。"""
    try:
        provenance = data["provenance"]
        return Memo(
            memo_id=data["memo_id"],
            handle=data["handle"],
            kind=MemoKind(data["kind"]),
            text=data["text"],
            provenance=None
            if provenance is None
            else MemoProvenance(
                source=MemoSource(provenance["source"]),
                certainty=MemoCertainty(provenance["certainty"]),
                source_from=provenance["source_from"],
            ),
            written_turn=data["written_turn"],
            edited_turn=data["edited_turn"],
            environment_name=data["environment_name"],
        )
    except DomainException as exc:
        raise ValueError(f"invalid being memo payload: {exc}") from exc


_ROUTE_KINDS: dict[type, str] = {
    SeenOrHeard: "seen_or_heard",
    ToldOrWritten: "told_or_written",
    OwnBodyState: "own_body_state",
    OwnAction: "own_action",
    EnvironmentNotice: "environment_notice",
}
_ROUTES: dict[str, Any] = {kind: route for route, kind in _ROUTE_KINDS.items()}


def _route_to_dict(route: Any) -> dict[str, Any]:
    return {"kind": _ROUTE_KINDS[type(route)]}


def _dict_to_route(data: dict[str, Any]) -> Any:
    return _ROUTES[data["kind"]]()


def _known_or_none(value: Any) -> Any:
    """「不明」は JSON の null で表す。分かっている欄は空でない文字列か bool なので、null と重ならない。"""
    return None if value is UNKNOWN else value


def _none_to_unknown(value: Any) -> Any:
    return UNKNOWN if value is None else value


def _order_to_dict(order: OccurrenceOrder | None) -> dict[str, Any] | None:
    return None if order is None else {"environment": order.environment, "value": order.value}


def _dict_to_order(data: dict[str, Any] | None) -> OccurrenceOrder | None:
    """起きた順を足す前に保存した出来事は持たない (design_decisions D1824-8)。"""
    return None if data is None else OccurrenceOrder(environment=data["environment"], value=data["value"])


def _observation_to_dict(observation: Observation) -> dict[str, Any]:
    return {
        "body": observation.body,
        "route": _route_to_dict(observation.route),
        "time": {"display": observation.time.display, "seconds": observation.time.seconds},
        "subject_is_self": observation.subject_is_self,
        "subject_name": _known_or_none(observation.subject_name),
        "source": _known_or_none(observation.source),
        "place": _known_or_none(observation.place),
        "addressed_to_self": _known_or_none(observation.addressed_to_self),
        "wants_wake": observation.wants_wake,
        "body_if_subject_unknown": observation.body_if_subject_unknown,
        "withheld_if_subject_unknown": observation.withheld_if_subject_unknown,
        "order": _order_to_dict(observation.order),
    }


def _dict_to_observation(data: dict[str, Any]) -> Observation:
    return Observation(
        body=data["body"],
        route=_dict_to_route(data["route"]),
        time=ObservedTime(display=data["time"]["display"], seconds=data["time"]["seconds"]),
        subject_is_self=data["subject_is_self"],
        subject_name=_none_to_unknown(data["subject_name"]),
        source=_none_to_unknown(data["source"]),
        place=_none_to_unknown(data["place"]),
        addressed_to_self=_none_to_unknown(data["addressed_to_self"]),
        wants_wake=data["wants_wake"],
        body_if_subject_unknown=data["body_if_subject_unknown"],
        withheld_if_subject_unknown=data["withheld_if_subject_unknown"],
        order=_dict_to_order(data.get("order")),
    )


def _thaw_json(value: Any) -> Any:
    if isinstance(value, FrozenJsonObject):
        return {name: _thaw_json(item) for name, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw_json(item) for item in value]
    return value


def _move_to_dict(move: AgentMove) -> dict[str, Any]:
    return {
        "call_id": move.call_id,
        "tool_name": move.tool_name,
        "arguments": _thaw_json(move.arguments),
        "expectation": move.expectation,
        "inner_thought": move.inner_thought,
    }


def _dict_to_move(data: dict[str, Any]) -> AgentMove:
    return AgentMove(
        call_id=data["call_id"],
        tool_name=data["tool_name"],
        arguments=data["arguments"],
        expectation=data["expectation"],
        inner_thought=data["inner_thought"],
    )


def _time_to_dict(time: ObservedTime) -> dict[str, Any]:
    return {"display": time.display, "seconds": time.seconds}


def _dict_to_time(data: dict[str, Any]) -> ObservedTime:
    return ObservedTime(display=data["display"], seconds=data["seconds"])


class _ExperienceToDict:
    def perceived(self, perception: Perception) -> dict[str, Any]:
        return {
            "kind": "perception",
            "turn": perception.turn,
            "observation": _observation_to_dict(perception.observation),
        }

    def attempted(self, attempt: Attempt, taken: ActionTaken) -> dict[str, Any]:
        return {
            **self.attempted_without_response(attempt),
            "response": {
                "taken": {
                    "call_id": taken.call_id,
                    "action_summary": taken.action_summary,
                    "accepted": taken.accepted,
                    "time": _time_to_dict(taken.time),
                    "order": _order_to_dict(taken.order),
                }
            },
        }

    def attempted_without_response(self, attempt: Attempt) -> dict[str, Any]:
        return {"kind": "attempt", **_attempt_fields_to_dict(attempt), "response": None}

    def attempted_in_old_world(self, attempt: Attempt, line: OldWorldPreformattedLine) -> dict[str, Any]:
        return {
            **self.attempted_without_response(attempt),
            "response": {
                "old_world_line": {
                    "call_id": line.call_id,
                    "body": line.body,
                    "time": _time_to_dict(line.time),
                    "order": _order_to_dict(line.order),
                }
            },
        }

    def lapsed(self, lapse: Lapse) -> dict[str, Any]:
        return {
            "kind": "lapse",
            "turn": lapse.turn,
            "body": lapse.body,
            "time": _time_to_dict(lapse.time),
            "order": _order_to_dict(lapse.order),
        }


def _dict_to_attempt_response(data: dict[str, Any] | None) -> AttemptResponse:
    if data is None:
        return AttemptNotAnsweredYet()
    if "taken" in data:
        taken = data["taken"]
        return AttemptTaken(
            ActionTaken(
                call_id=taken["call_id"],
                action_summary=taken["action_summary"],
                accepted=taken["accepted"],
                time=_dict_to_time(taken["time"]),
                order=_dict_to_order(taken["order"]),
            )
        )
    line = data["old_world_line"]
    return OldWorldPreformattedLine(
        call_id=line["call_id"],
        body=line["body"],
        time=_dict_to_time(line["time"]),
        order=_dict_to_order(line["order"]),
    )


def _dict_to_attempt(data: dict[str, Any], *, response: AttemptResponse = AttemptNotAnsweredYet()) -> Attempt:
    # 書けなかったメモの理由と呼び出しの文を足す前 (D2240) の試みには、どちらも無い。
    return Attempt(
        turn=data["turn"],
        move=_dict_to_move(data["move"]),
        response=response,
        memo_rejections=tuple(data["memo_rejections"]) if "memo_rejections" in data else (),
        call_text=data["call_text"] if "call_text" in data else None,
    )


def _dict_to_experience(data: dict[str, Any]) -> Perception | Attempt | Lapse:
    kind = data["kind"]
    if kind == "perception":
        return Perception(turn=data["turn"], observation=_dict_to_observation(data["observation"]))
    if kind == "attempt":
        return _dict_to_attempt(data, response=_dict_to_attempt_response(data["response"]))
    if kind == "lapse":
        return Lapse(
            turn=data["turn"],
            body=data["body"],
            time=_dict_to_time(data["time"]),
            order=_dict_to_order(data["order"]),
        )
    raise KeyError(f"unknown experience kind {kind!r}")


def being_short_term_memory_to_dict(memory: ShortTermMemory) -> dict[str, Any]:
    to_dict = _ExperienceToDict()
    return {
        "experiences": [experience.show_to(to_dict) for experience in memory.experiences],
        "recent_from": memory.recent_from,
        "awaiting": None if memory.awaiting is None else _attempt_fields_to_dict(memory.awaiting),
        "awaited_backstory": None
        if memory.awaited_backstory is None
        else {"until_turn": memory.awaited_backstory.until_turn, "since_turn": memory.awaited_backstory.since_turn},
        "backstories": [
            {"flow": b.flow, "mood": b.mood, "written_turn": b.written_turn, "until_turn": b.until_turn}
            for b in memory.backstories
        ],
        "written_in_episodes": [
            {"first_turn": span.first_turn, "until_turn": span.until_turn} for span in memory.written_in_episodes.spans
        ],
    }


def _attempt_fields_to_dict(attempt: Attempt) -> dict[str, Any]:
    return {
        "turn": attempt.turn,
        "move": _move_to_dict(attempt.move),
        "memo_rejections": list(attempt.memo_rejections),
        "call_text": attempt.call_text,
    }


def _dict_to_awaited_backstory(data: dict[str, Any]) -> AwaitedBackstory | None:
    """前の名前の ``request`` (``requested_turn``) だけを持つ payload も読む (design_decisions D1824-17)。"""
    if "awaited_backstory" in data:
        awaited = data["awaited_backstory"]
        return None if awaited is None else AwaitedBackstory(**awaited)
    request = data.get("request")
    if request is None:
        return None
    return AwaitedBackstory(until_turn=request["until_turn"], since_turn=request["requested_turn"])


#: 短期記憶に後から足した欄。足す前の snapshot には無いので、無ければまだ何も書いていないとして読む (design_decisions D2296)。
#: 書いたターンの範囲 (written_in_episodes) を持つ前の snapshot は、印 (written_in_episodes_until) までを全部書いたとして読む (design_decisions D2417)。
ADDED_SHORT_TERM_MEMORY_FIELDS: frozenset[str] = frozenset({"written_in_episodes_until", "written_in_episodes"})


def _added_field(data: dict[str, Any], name: str) -> Any:
    if name not in ADDED_SHORT_TERM_MEMORY_FIELDS:
        raise KeyError(f"{name} is not registered as an added field")
    return data.get(name)


def _dict_to_written_in_episodes(data: dict[str, Any]) -> TurnsWrittenInEpisodes:
    spans = _added_field(data, "written_in_episodes")
    if spans is not None:
        return TurnsWrittenInEpisodes(
            tuple(TurnSpan(first_turn=span["first_turn"], until_turn=span["until_turn"]) for span in spans)
        )
    until = _added_field(data, "written_in_episodes_until")
    return TurnsWrittenInEpisodes() if until is None else TurnsWrittenInEpisodes.up_to(until)


def dict_to_being_short_term_memory(data: dict[str, Any], *, being_id: BeingId) -> ShortTermMemory:
    try:
        experiences = tuple(_dict_to_experience(experience) for experience in data["experiences"])
        awaiting = data.get("awaiting")
        awaited = _dict_to_awaited_backstory(data)
        return ShortTermMemory(
            being_id,
            experiences=experiences,
            backstories=tuple(
                Backstory(
                    flow=b["flow"],
                    mood=b["mood"],
                    written_turn=b["written_turn"],
                    # 範囲の終わりを足す前のいきさつは、書いたターンまでをまとめたとみなす (design_decisions D1824-11)。
                    until_turn=b.get("until_turn", b["written_turn"]),
                )
                for b in data["backstories"]
            ),
            recent_from=data.get("recent_from", 1),
            awaiting=None if awaiting is None else _dict_to_attempt(awaiting),
            awaited_backstory=awaited,
            written_in_episodes=_dict_to_written_in_episodes(data),
        )
    except DomainException as exc:
        raise ValueError(f"invalid being short-term memory payload: {exc}") from exc


def visited_place_to_dict(place: VisitedPlace) -> dict[str, Any]:
    return {"environment_name": place.environment_name, "place": place.place}


def dict_to_visited_place(data: dict[str, Any]) -> VisitedPlace:
    try:
        return VisitedPlace(environment_name=data["environment_name"], place=data["place"])
    except DomainException as exc:
        raise ValueError(f"invalid visited place payload: {exc}") from exc
