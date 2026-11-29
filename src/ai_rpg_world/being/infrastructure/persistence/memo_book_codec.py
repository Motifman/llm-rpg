from __future__ import annotations

from typing import final

from ai_rpg_world.being.domain.memo_book import (
    Memo,
    MemoBookMemento,
    MemoCertainty,
    MemoKind,
    MemoProvenance,
    MemoSource,
)
from ai_rpg_world.being.infrastructure.persistence.being_json import being_id_from_json, optional_str_from_json
from ai_rpg_world.persistence.json_parts import (
    enum_from_json,
    enum_to_json,
    exact_fields,
    json_int,
    json_str,
    optional_from_json,
    ordered_items,
)

_FIELDS = ("memo_id", "handle", "kind", "text", "provenance", "written_turn", "edited_turn", "environment_name")


def _provenance_to_json(provenance: MemoProvenance) -> object:
    return {
        "source": enum_to_json(provenance.source),
        "certainty": enum_to_json(provenance.certainty),
        "source_from": provenance.source_from,
    }


def _provenance_from_json(raw: object) -> MemoProvenance:
    fields = exact_fields(raw, ("source", "certainty", "source_from"))
    return MemoProvenance(
        source=enum_from_json(fields["source"], MemoSource),
        certainty=enum_from_json(fields["certainty"], MemoCertainty),
        source_from=optional_str_from_json(fields["source_from"]),
    )


def _memo_to_json(memo: Memo) -> object:
    return {
        "memo_id": memo.memo_id,
        "handle": memo.handle,
        "kind": enum_to_json(memo.kind),
        "text": memo.text,
        "provenance": None if memo.provenance is None else _provenance_to_json(memo.provenance),
        "written_turn": memo.written_turn,
        "edited_turn": memo.edited_turn,
        "environment_name": memo.environment_name,
    }


def _memo_from_json(raw: object) -> Memo:
    fields = exact_fields(raw, _FIELDS)
    return Memo(
        memo_id=json_str(fields["memo_id"]),
        handle=json_str(fields["handle"]),
        kind=enum_from_json(fields["kind"], MemoKind),
        text=json_str(fields["text"]),
        provenance=optional_from_json(fields["provenance"], _provenance_from_json),
        written_turn=json_int(fields["written_turn"]),
        edited_turn=optional_from_json(fields["edited_turn"], json_int),
        environment_name=json_str(fields["environment_name"]),
    )


@final
class MemoBookCodec:
    kind = "memo_book"
    version = 1
    memento_type = MemoBookMemento

    def to_json(self, memento: MemoBookMemento) -> object:
        return {"being_id": memento.being_id.value, "memos": [_memo_to_json(m) for m in memento.memos]}

    def from_json(self, raw: object) -> MemoBookMemento:
        fields = exact_fields(raw, ("being_id", "memos"))
        return MemoBookMemento(
            being_id=being_id_from_json(fields["being_id"]),
            memos=ordered_items(fields["memos"], _memo_from_json),
        )
