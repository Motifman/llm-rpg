from __future__ import annotations

from typing import final

from ai_rpg_world.being.domain.visited_places import VisitedPlace, VisitedPlacesMemento
from ai_rpg_world.being.infrastructure.persistence.being_json import being_id_from_json
from ai_rpg_world.persistence.json_parts import exact_fields, json_str, ordered_items


def _place_from_json(raw: object) -> VisitedPlace:
    fields = exact_fields(raw, ("environment_name", "place"))
    return VisitedPlace(environment_name=json_str(fields["environment_name"]), place=json_str(fields["place"]))


@final
class VisitedPlacesCodec:
    kind = "visited_places"
    version = 1
    memento_type = VisitedPlacesMemento

    def to_json(self, memento: VisitedPlacesMemento) -> object:
        return {
            "being_id": memento.being_id.value,
            "places": [{"environment_name": p.environment_name, "place": p.place} for p in memento.places],
        }

    def from_json(self, raw: object) -> VisitedPlacesMemento:
        fields = exact_fields(raw, ("being_id", "places"))
        return VisitedPlacesMemento(
            being_id=being_id_from_json(fields["being_id"]),
            places=ordered_items(fields["places"], _place_from_json),
        )
