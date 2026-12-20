"""run の配線 (GameWorldPlay) で観測所の点検 v2 を回したとき、燃料庫の解氷弁と機関室の送油弁が 1 巡り以内に両方開けば凍結が止まり、揃わなければ開けた人にレバーが戻ったと届くことを、次のプロンプトで確かめる (#2624)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.experiment.infrastructure.station_play_following_a_plan import (
    EVERYONE,
    PeopleFollowingThePlan,
    play_station,
)

_MORI, _SENA, _KUZE, _AOI, _HAGI, _YURA, _JIN, _SAKI = EVERYONE
_PLACES = {
    "hagi": "fuel_bay",
    "yura": "fuel_bay",
    "saki": "machine_room",
    "kuze": "storage",
    "mori": "storage",
    "sena": "storage",
}
_FREEZE = {"target": "制御端末", "how": "燃料を凍結させる"}
_THAW = {"target": "解氷弁", "how": "解氷弁を開く準備をする"}
_OIL_FEED = {"target": "送油弁", "how": "送油弁を開く準備をする"}
_STRIKE = {"target": _MORI, "how": "人を襲う"}
_REPORT = {"target": _MORI, "how": "倒れている者を見つけたと知らせる"}
_STOPPED = "警報が止まった。二つの弁が開き、配管に熱が戻った。"
_FELL_BACK = "レバーが元に戻った。二人が同じ頃に開けなければ噛み合わない。"
_STOPPED_BY_MEETING = "凍結は止まった。配管に熱が戻っている。"
_ALARM_OF_THE_FIRST_TICK = "観測所じゅうに警報が鳴った。"
_ALARM_OF_THE_SEVENTH_TICK = "発電機の回転が落ちはじめた。あと 2 ターンぶん。"


def _play(
    people: PeopleFollowingThePlan, rounds: int, *, folder: Path | None = None, resuming_after_ticks: int | None = None
) -> None:
    play_station(people, rounds, _PLACES, folder=folder, resuming_after_ticks=resuming_after_ticks)


def _everyone_at(round_number: int) -> dict[str, list[int]]:
    return {name: [round_number] for name in EVERYONE}


@pytest.mark.parametrize("saki_opens_at", [3, 4], ids=["same_round", "next_round"])
def test_both_valves_within_a_round_stop_the_freeze(saki_opens_at: int) -> None:
    """1 巡り目に燃料が凍り、ハギが 3 巡り目に解氷弁を、サキが同じ巡りか次の巡りに送油弁を開けると、サキの開けた巡りに、警報が止まった知らせが 8 人全員に届く。レバーが戻った知らせと、その後の警報は誰にも届かない。"""
    people = PeopleFollowingThePlan({(1, _JIN): _FREEZE, (3, _HAGI): _THAW, (saki_opens_at, _SAKI): _OIL_FEED})

    _play(people, rounds=9)

    assert people.rounds_told(_STOPPED) == _everyone_at(saki_opens_at)
    assert people.rounds_told(_FELL_BACK) == {}
    assert people.rounds_told(_ALARM_OF_THE_SEVENTH_TICK) == {}


def test_valve_two_rounds_later_is_too_late() -> None:
    """ハギが 2 巡り目に解氷弁を、サキが 4 巡り目に送油弁を開けると凍結は止まらず、レバーが戻った知らせが、開けた 2 巡り後にそれぞれ本人だけに届く。"""
    people = PeopleFollowingThePlan({(1, _JIN): _FREEZE, (2, _HAGI): _THAW, (4, _SAKI): _OIL_FEED})

    _play(people, rounds=9)

    assert people.rounds_told(_STOPPED) == {}
    assert people.rounds_told(_FELL_BACK) == {_HAGI: [4], _SAKI: [6]}
    assert people.rounds_told(_ALARM_OF_THE_SEVENTH_TICK) == _everyone_at(8)


def test_two_people_at_the_same_valve_are_both_told_it_fell_back() -> None:
    """ハギとユラが 2 巡り目に同じ解氷弁を開け、送油弁を誰も開けないと、レバーが戻った知らせは 4 巡り目にハギとユラの両方に届く。"""
    people = PeopleFollowingThePlan({(1, _JIN): _FREEZE, (2, _HAGI): _THAW, (2, _YURA): _THAW})

    _play(people, rounds=5)

    assert people.rounds_told(_FELL_BACK) == {_HAGI: [4], _YURA: [4]}


def test_window_is_counted_from_the_last_time_a_valve_was_opened() -> None:
    """ハギが 2 巡り目に、ユラが 3 巡り目に同じ解氷弁を開け、サキが 4 巡り目に送油弁を開けると、最後に開けた 3 巡り目から数えるので凍結が止まり、レバーが戻った知らせは誰にも届かない。"""
    people = PeopleFollowingThePlan({(1, _JIN): _FREEZE, (2, _HAGI): _THAW, (3, _YURA): _THAW, (4, _SAKI): _OIL_FEED})

    _play(people, rounds=6)

    assert people.rounds_told(_STOPPED) == _everyone_at(4)
    assert people.rounds_told(_FELL_BACK) == {}


def test_lever_falls_back_even_after_a_meeting_stopped_the_freeze() -> None:
    """ハギが 2 巡り目に解氷弁を開け、3 巡り目にセナが倒れているモリを知らせて話し合いが凍結を止めても、4 巡り目にハギへレバーが戻った知らせが届く。二つの弁が開いた知らせは届かない。"""
    people = PeopleFollowingThePlan({(1, _JIN): _FREEZE, (1, _KUZE): _STRIKE, (2, _HAGI): _THAW, (3, _SENA): _REPORT})

    _play(people, rounds=5)

    assert people.rounds_told(_STOPPED_BY_MEETING) == {name: [3] for name in EVERYONE if name != _MORI}
    assert people.rounds_told(_FELL_BACK) == {_HAGI: [4]}
    assert people.rounds_told(_STOPPED) == {}


def test_valves_of_an_earlier_freeze_do_not_count_in_the_next_one(tmp_path: Path) -> None:
    """1 度目の凍結を 2 人が 2 巡り目に止め、端末がまた使えるまで 23 ターン待って 2 度目に凍ると、次の巡りにサキが送油弁だけを開けても止まらず、レバーが戻った知らせがその 2 ターン後にサキへ届く。"""
    people = PeopleFollowingThePlan(
        {
            (1, _JIN): _FREEZE,
            (2, _HAGI): _THAW,
            (2, _SAKI): _OIL_FEED,
            (4, _JIN): _FREEZE,
            (5, _SAKI): _OIL_FEED,
        }
    )

    _play(people, rounds=3, folder=tmp_path)
    _play(people, rounds=4, folder=tmp_path, resuming_after_ticks=23)

    assert people.rounds_told(_STOPPED) == _everyone_at(2)
    assert people.rounds_told(_ALARM_OF_THE_FIRST_TICK)[_MORI] == [2, 28]
    assert people.rounds_told(_FELL_BACK) == {_SAKI: [30]}


@pytest.mark.parametrize(
    ("saki_opens_at", "stopped", "fell_back"),
    [(3, _everyone_at(3), {}), (4, {}, {_HAGI: [4], _SAKI: [6]})],
    ids=["next_round", "two_rounds_later"],
)
def test_opened_valve_is_remembered_across_a_resume(
    tmp_path: Path, saki_opens_at: int, stopped: dict[str, list[int]], fell_back: dict[str, list[int]]
) -> None:
    """ハギが解氷弁を開けた 2 巡り目で run を止めて続きから回しても、サキが 3 巡り目に送油弁を開ければ凍結が止まり、4 巡り目なら止まらずに、止めずに回したときと同じ巡りにレバーが戻る。"""
    people = PeopleFollowingThePlan({(1, _JIN): _FREEZE, (2, _HAGI): _THAW, (saki_opens_at, _SAKI): _OIL_FEED})

    _play(people, rounds=2, folder=tmp_path)
    _play(people, rounds=4, folder=tmp_path, resuming_after_ticks=0)

    assert people.rounds_told(_STOPPED) == stopped
    assert people.rounds_told(_FELL_BACK) == fell_back
