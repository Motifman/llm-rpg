from __future__ import annotations

from typing import final

from ai_rpg_world.being.domain.episode import EpisodeIndex, EpisodeMemento, IndexRevision
from ai_rpg_world.being.infrastructure.persistence.being_json import being_id_from_json
from ai_rpg_world.persistence.json_parts import exact_fields, json_int, json_str, optional_from_json, ordered_items

_FIELDS = (
    "being_id",
    "episode_id",
    "handle",
    "environment_name",
    "written_turn",
    "index",
    "body",
    "recall_count",
    "last_recalled_turn",
    "index_history",
)


def _index_to_json(index: EpisodeIndex) -> object:
    return {"summary": index.summary, "recall_when": index.recall_when}


def _index_from_json(raw: object) -> EpisodeIndex:
    fields = exact_fields(raw, ("summary", "recall_when"))
    return EpisodeIndex(summary=json_str(fields["summary"]), recall_when=json_str(fields["recall_when"]))


def _revision_from_json(raw: object) -> IndexRevision:
    fields = exact_fields(raw, ("previous", "revised_turn"))
    return IndexRevision(previous=_index_from_json(fields["previous"]), revised_turn=json_int(fields["revised_turn"]))


@final
class EpisodeCodec:
    kind = "episode"
    version = 1
    memento_type = EpisodeMemento

    def to_json(self, memento: EpisodeMemento) -> object:
        return {
            "being_id": memento.being_id.value,
            "episode_id": memento.episode_id,
            "handle": memento.handle,
            "environment_name": memento.environment_name,
            "written_turn": memento.written_turn,
            "index": _index_to_json(memento.index),
            "body": memento.body,
            "recall_count": memento.recall_count,
            "last_recalled_turn": memento.last_recalled_turn,
            "index_history": [
                {"previous": _index_to_json(r.previous), "revised_turn": r.revised_turn} for r in memento.index_history
            ],
        }

    def from_json(self, raw: object) -> EpisodeMemento:
        fields = exact_fields(raw, _FIELDS)
        return EpisodeMemento(
            being_id=being_id_from_json(fields["being_id"]),
            episode_id=json_str(fields["episode_id"]),
            handle=json_str(fields["handle"]),
            environment_name=json_str(fields["environment_name"]),
            written_turn=json_int(fields["written_turn"]),
            index=_index_from_json(fields["index"]),
            body=json_str(fields["body"]),
            recall_count=json_int(fields["recall_count"]),
            last_recalled_turn=optional_from_json(fields["last_recalled_turn"], json_int),
            index_history=ordered_items(fields["index_history"], _revision_from_json),
        )
