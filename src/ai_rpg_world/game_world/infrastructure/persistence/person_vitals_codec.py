from __future__ import annotations

from typing import final

from ai_rpg_world.game_world.domain.action.action_attempt import DoesNotUseBody, Exertion, UsesBody
from ai_rpg_world.game_world.domain.people import TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.person.life_state import (
    Alive,
    Dead,
    Down,
    FallCause,
    LifeState,
    Starvation,
    StruckByMonster,
    StruckByPerson,
    SufferedStatusEffect,
    WorldHappening,
)
from ai_rpg_world.game_world.domain.person.person_vitals import Busy, NotBusy, PersonVitalsMemento
from ai_rpg_world.game_world.domain.person.shown_body import LastShownBody, NothingShownYet, ShownBody
from ai_rpg_world.game_world.domain.person.status_effect import StatusEffectMemento
from ai_rpg_world.game_world.domain.value_object import (
    FatigueAmount,
    HitPoints,
    HungerAmount,
    MonsterId,
    StatusEffectType,
    WorldTick,
)
from ai_rpg_world.game_world.infrastructure.persistence.json_parts import (
    hit_points_from_json,
    hit_points_to_json,
    person_id_from_json,
    world_tick_from_json,
)
from ai_rpg_world.persistence.json_parts import (
    JsonUnion,
    JsonUnionMember,
    distinct_items,
    exact_fields,
    json_int,
    json_str,
    keyed_items,
)


def _struck_by_person_from_json(raw: object) -> StruckByPerson:
    return StruckByPerson(person_id_from_json(exact_fields(raw, ("person",))["person"]))


_FALL_CAUSE: JsonUnion[FallCause] = JsonUnion(
    JsonUnionMember(
        "struck_by_person", StruckByPerson, lambda cause: {"person": cause.person.value}, _struck_by_person_from_json
    ),
    JsonUnionMember(
        "struck_by_monster",
        StruckByMonster,
        lambda cause: {"monster": cause.monster.value},
        lambda raw: StruckByMonster(MonsterId(json_str(exact_fields(raw, ("monster",))["monster"]))),
    ),
    JsonUnionMember.fieldless("starvation", Starvation()),
    JsonUnionMember(
        "suffered_status_effect",
        SufferedStatusEffect,
        lambda cause: {"kind": cause.kind.value},
        lambda raw: SufferedStatusEffect(StatusEffectType(json_str(exact_fields(raw, ("kind",))["kind"]))),
    ),
    JsonUnionMember.fieldless("world_happening", WorldHappening()),
)


def _down_from_json(raw: object) -> Down:
    fields = exact_fields(raw, ("fell_at", "cause"))
    return Down(fell_at=world_tick_from_json(fields["fell_at"]), cause=_FALL_CAUSE.from_json(fields["cause"]))


def _dead_from_json(raw: object) -> Dead:
    return Dead(died_at=world_tick_from_json(exact_fields(raw, ("died_at",))["died_at"]))


_LIFE_STATE: JsonUnion[LifeState] = JsonUnion(
    JsonUnionMember.fieldless("alive", Alive()),
    JsonUnionMember(
        "down",
        Down,
        lambda down: {"fell_at": down.fell_at.value, "cause": _FALL_CAUSE.to_json(down.cause)},
        _down_from_json,
    ),
    JsonUnionMember("dead", Dead, lambda dead: {"died_at": dead.died_at.value}, _dead_from_json),
)


_EXERTION: JsonUnion[Exertion] = JsonUnion(
    JsonUnionMember.fieldless("uses_body", UsesBody()),
    JsonUnionMember.fieldless("does_not_use_body", DoesNotUseBody()),
)


def _busy_to_json(busy: Busy) -> object:
    return {
        "until": busy.until.value,
        "doing": {
            "template": busy.doing.template.template,
            "people": {key: person.value for key, person in busy.doing.people.items()},
        },
        "exertion": _EXERTION.to_json(busy.exertion),
    }


def _busy_from_json(raw: object) -> Busy:
    fields = exact_fields(raw, ("until", "doing", "exertion"))
    doing = exact_fields(fields["doing"], ("template", "people"))
    return Busy(
        until=world_tick_from_json(fields["until"]),
        doing=TextAboutPeople(
            template=TextWithUnassignedPeople(json_str(doing["template"])),
            people=keyed_items(doing["people"], str, person_id_from_json),
        ),
        exertion=_EXERTION.from_json(fields["exertion"]),
    )


_BUSY: JsonUnion[Busy | NotBusy] = JsonUnion(
    JsonUnionMember("busy", Busy, _busy_to_json, _busy_from_json),
    JsonUnionMember.fieldless("not_busy", NotBusy()),
)


def _shown_body_from_json(raw: object) -> ShownBody:
    fields = exact_fields(raw, ("hp", "hunger", "fatigue"))
    return ShownBody(
        hp=hit_points_from_json(fields["hp"]),
        hunger=HungerAmount(json_int(fields["hunger"])),
        fatigue=FatigueAmount(json_int(fields["fatigue"])),
    )


_LAST_SHOWN: JsonUnion[LastShownBody] = JsonUnion(
    JsonUnionMember(
        "shown",
        ShownBody,
        lambda shown: {
            "hp": hit_points_to_json(shown.hp),
            "hunger": shown.hunger.value,
            "fatigue": shown.fatigue.value,
        },
        _shown_body_from_json,
    ),
    JsonUnionMember.fieldless("nothing_shown_yet", NothingShownYet()),
)


def _status_effect_from_json(raw: object) -> StatusEffectMemento:
    fields = exact_fields(raw, ("kind", "expires_at"))
    return StatusEffectMemento(StatusEffectType(json_str(fields["kind"])), world_tick_from_json(fields["expires_at"]))


@final
class PersonVitalsCodec:
    kind = "person_vitals"
    version = 4
    memento_type = PersonVitalsMemento

    def to_json(self, memento: PersonVitalsMemento) -> object:
        return {
            "person": memento.person.value,
            "hp": hit_points_to_json(memento.hp),
            "life_state": _LIFE_STATE.to_json(memento.life_state),
            "hunger": memento.hunger.value,
            "fatigue": memento.fatigue.value,
            "status_effects": [
                {"kind": effect.kind.value, "expires_at": effect.expires_at.value}
                for effect in sorted(memento.status_effects, key=lambda effect: effect.kind.value)
            ],
            "busy": _BUSY.to_json(memento.busy),
            "last_shown": _LAST_SHOWN.to_json(memento.last_shown),
        }

    def from_json(self, raw: object) -> PersonVitalsMemento:
        fields = exact_fields(
            raw, ("person", "hp", "life_state", "hunger", "fatigue", "status_effects", "busy", "last_shown")
        )
        return PersonVitalsMemento(
            person=person_id_from_json(fields["person"]),
            hp=hit_points_from_json(fields["hp"]),
            life_state=_LIFE_STATE.from_json(fields["life_state"]),
            hunger=HungerAmount(json_int(fields["hunger"])),
            fatigue=FatigueAmount(json_int(fields["fatigue"])),
            status_effects=distinct_items(fields["status_effects"], _status_effect_from_json),
            busy=_BUSY.from_json(fields["busy"]),
            last_shown=_LAST_SHOWN.from_json(fields["last_shown"]),
        )
