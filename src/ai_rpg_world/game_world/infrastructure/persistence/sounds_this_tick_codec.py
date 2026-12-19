from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.sound import (
    MadeByNoMonster,
    NotedSound,
    SoundLevel,
    SoundReach,
    SoundsThisTickMemento,
)
from ai_rpg_world.game_world.domain.value_object import MonsterId, SpotId
from ai_rpg_world.game_world.infrastructure.persistence.json_parts import world_id_from_json, world_tick_from_json
from ai_rpg_world.persistence.json_parts import exact_fields, json_int, json_str, optional_from_json, ordered_items


def _sound_to_json(sound: NotedSound) -> object:
    return {
        "origin": sound.origin.value,
        # 届いた範囲は辞書なので、保存し直すたびに行が揺れないよう場所の名前で並べる
        "reach": [
            {"spot": spot.value, "level": level.value}
            for spot, level in sorted(sound.reach.levels.items(), key=lambda item: item[0].value)
        ],
        "at": sound.at.value,
        "made_by": None if isinstance(sound.made_by, MadeByNoMonster) else sound.made_by.value,
    }


def _level_from_json(raw: object) -> tuple[SpotId, SoundLevel]:
    fields = exact_fields(raw, ("spot", "level"))
    return SpotId(json_str(fields["spot"])), SoundLevel(json_int(fields["level"]))


def _sound_from_json(raw: object) -> NotedSound:
    fields = exact_fields(raw, ("origin", "reach", "at", "made_by"))
    made_by = optional_from_json(fields["made_by"], lambda raw_id: MonsterId(json_str(raw_id)))
    return NotedSound(
        origin=SpotId(json_str(fields["origin"])),
        reach=SoundReach(levels=dict(ordered_items(fields["reach"], _level_from_json))),
        at=world_tick_from_json(fields["at"]),
        made_by=MadeByNoMonster() if made_by is None else made_by,
    )


@final
class SoundsThisTickCodec:
    kind = "sounds_this_tick"
    version = 1
    memento_type = SoundsThisTickMemento

    def to_json(self, memento: SoundsThisTickMemento) -> object:
        return {"world_id": memento.world_id.value, "sounds": [_sound_to_json(sound) for sound in memento.sounds]}

    def from_json(self, raw: object) -> SoundsThisTickMemento:
        fields = exact_fields(raw, ("world_id", "sounds"))
        return SoundsThisTickMemento(
            world_id=world_id_from_json(fields["world_id"]), sounds=ordered_items(fields["sounds"], _sound_from_json)
        )
