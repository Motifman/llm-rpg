from __future__ import annotations

from dataclasses import replace

from ai_rpg_world.being.contract import (
    UNKNOWN,
    Description,
    Observation,
    ObservedTime,
    OccurrenceOrder,
    Orientation,
    PersonInText,
    SeenOrHeard,
    TextWithPeople,
    UnidentifiedPerson,
)
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.game_world.domain.value_object import PersonId, WorldId
from ai_rpg_world.game_world.domain.value_object.readiness_to_act import FreeToAct
from ai_rpg_world.play_session.domain.cast import Cast, CastMember
from ai_rpg_world.play_session.domain.turn_rounds import Acted, ChoiceFailed, RoundCount, TurnRounds, Waited

WORLD = WorldId("mine_village_v2#1")
HARU, SAYO, GEN, MIO = PersonId("haru"), PersonId("sayo"), PersonId("gen"), PersonId("mio")

CALL_TO_MIO = Observation(
    body=TextWithPeople(
        "{caller}が「ミオ、こっちだ」と呼んだ",
        {"caller": PersonInText(handle=1, appearance="測量の道具を背負った女", visible_name="ハル")},
    ),
    route=SeenOrHeard(),
    time=ObservedTime(display="Day 1 深夜 0:30", seconds=1800),
    subject_is_self=False,
    subject_name="ハル",
    source=UNKNOWN,
    place="北の竪坑口",
    addressed_to_self=True,
    wants_wake=True,
    order=OccurrenceOrder(environment="mine_village_v2#1", value=7),
)


QUESTION_TO_HARU = replace(CALL_TO_MIO, body="ゲンが「ハル、地図は？」と尋ねた", subject_name="ゲン", wants_wake=None)


def turn_rounds_in_the_middle_of_round_two() -> TurnRounds:
    """1 巡り目にサヨが待ち、ゲンが選べず、2 巡り目はハルが尋ねられてから 3 人が選び始め、ゲンがまた選べず、ミオに呼びかけが預かられている。"""
    rounds = TurnRounds(WORLD, round_limit=RoundCount(10), wake_waiting_after=RoundCount(3))
    everyone = {person: FreeToAct() for person in (HARU, SAYO, GEN, MIO)}
    rounds.open_round(everyone)
    rounds.finish_turn(HARU, Acted())
    rounds.finish_turn(SAYO, Waited())
    rounds.finish_turn(GEN, ChoiceFailed("TimeoutError: no reply"))
    rounds.finish_turn(MIO, Acted())
    rounds.close_round()
    rounds.open_round(everyone)
    rounds.notice_observation(HARU, QUESTION_TO_HARU)
    rounds.begin_choosing(rounds.due_turns())
    rounds.notice_observation(MIO, CALL_TO_MIO)
    rounds.finish_turn(GEN, ChoiceFailed("ValueError: unknown tool"))
    rounds.clear_events()
    return rounds


ORIENTATION = Orientation(
    (
        Description(heading="この世界について", text="冬が近い廃村。"),
        Description(
            heading="ここにいる人",
            text=TextWithPeople(
                "{a}と{b}がいる。",
                {"a": PersonInText(handle=3, appearance="背の高い男", visible_name="ゲン"), "b": UnidentifiedPerson()},
            ),
        ),
    )
)


def briefed_cast() -> Cast:
    """ゲンとサヨの 2 人を配役し、ゲンにだけ取り決めを渡した配役。"""
    cast = Cast(
        WORLD,
        "廃坑の山村",
        (CastMember(GEN, BeingId("being_gen"), "ゲン"), CastMember(SAYO, BeingId("being_sayo"), "サヨ")),
    )
    cast.brief(
        GEN, orientation=ORIENTATION, imposed_goal="金庫を開ける", known_people=(SAYO,), known_facts="坑道は暗い。"
    )
    cast.clear_events()
    return cast
