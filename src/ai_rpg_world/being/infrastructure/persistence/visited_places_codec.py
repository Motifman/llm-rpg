from __future__ import annotations

from typing import final

from ai_rpg_world.being.domain.visited_places import VisitedPlace, VisitedPlacesMemento, WalkedPath
from ai_rpg_world.being.infrastructure.persistence.being_json import being_id_from_json
from ai_rpg_world.persistence.json_parts import exact_fields, json_str, optional_from_json, ordered_items


def _place_to_json(place: VisitedPlace) -> dict[str, str]:
    return {"environment_name": place.environment_name, "place": place.place}


def _place_from_json(raw: object) -> VisitedPlace:
    fields = exact_fields(raw, ("environment_name", "place"))
    return VisitedPlace(environment_name=json_str(fields["environment_name"]), place=json_str(fields["place"]))


def _path_from_json(raw: object) -> WalkedPath:
    fields = exact_fields(raw, ("environment_name", "one_end", "other_end"))
    return WalkedPath(
        environment_name=json_str(fields["environment_name"]),
        one_end=json_str(fields["one_end"]),
        other_end=json_str(fields["other_end"]),
    )


@final
class VisitedPlacesCodec:
    kind = "visited_places"
    version = 2
    memento_type = VisitedPlacesMemento

    def to_json(self, memento: VisitedPlacesMemento) -> object:
        return {
            "being_id": memento.being_id.value,
            "places": [_place_to_json(p) for p in memento.places],
            "paths": [
                {"environment_name": p.environment_name, "one_end": p.one_end, "other_end": p.other_end}
                for p in memento.paths
            ],
            "last_place": None if memento.last_place is None else _place_to_json(memento.last_place),
        }

    def from_json(self, raw: object) -> VisitedPlacesMemento:
        fields = exact_fields(raw, ("being_id", "places", "paths", "last_place"))
        return VisitedPlacesMemento(
            being_id=being_id_from_json(fields["being_id"]),
            places=ordered_items(fields["places"], _place_from_json),
            paths=ordered_items(fields["paths"], _path_from_json),
            last_place=optional_from_json(fields["last_place"], _place_from_json),
        )
