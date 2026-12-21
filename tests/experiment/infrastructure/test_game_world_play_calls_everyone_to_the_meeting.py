"""run の配線 (GameWorldPlay) で観測所の点検 v2 を回したとき、緊急招集と倒れた人の知らせで、姿の無い人の名前が誰にどの文で、どの順に届くかを、Being の短期記憶に入った文で確かめる (#2636)。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from ai_rpg_world.being.application.being_store import BeingScope, BeingSession
from ai_rpg_world.being.application.names_for_people import text_naming_people
from ai_rpg_world.being.contract import TextWithPeople
from ai_rpg_world.being.domain.short_term_memory import Perception
from ai_rpg_world.being.infrastructure.persistence.sqlite_being_store import SqliteBeingStore
from tests.experiment.infrastructure.station_play_following_a_plan import (
    EVERYONE,
    PeopleFollowingThePlan,
    Plan,
    play_station,
)

_MORI, _SENA, _KUZE, _AOI, _HAGI, _YURA, _JIN, _SAKI = EVERYONE
_PLACES = {
    "kuze": "storage",
    "mori": "storage",
    "hagi": "storage",
    "jin": "fuel_bay",
    "sena": "fuel_bay",
    "yura": "hall",
    "aoi": "hall",
    "saki": "hall",
}
_PRESS = {"target": "緊急招集ボタン", "how": "緊急招集ボタンを押す"}
_ONLY_TALK = "ここでできるのは、話すことと投票だけになった。"
_STOPPED_BY_MEETING = "凍結は止まった。配管に熱が戻っている。"


def _strikes(whom: str) -> dict[str, str]:
    return {"target": whom, "how": "人を襲う"}


def _reports(whom: str) -> dict[str, str]:
    return {"target": whom, "how": "倒れている者を見つけたと知らせる"}


_KILL_MORI: Plan = {(1, _KUZE): _strikes(_MORI)}
_KILL_MORI_AND_SENA: Plan = {**_KILL_MORI, (1, _JIN): _strikes(_SENA)}


@dataclass(frozen=True)
class _MemoriesLeft:
    """run が残した beings.sqlite の短期記憶。"""

    beings_file: Path

    def told(self, name: str) -> list[str]:
        """``name`` の短期記憶に届いた順に入った、本人が読む文。"""
        store = SqliteBeingStore.open(self.beings_file)
        beings = store.being_ids()

        def texts(session: BeingSession) -> list[str]:
            [being] = [one for one in beings if session.beings().get(one).persona.name == name]
            bodies = [
                experience.observation.body
                for experience in session.short_term_memories().get(being).experiences
                if isinstance(experience, Perception)
            ]
            return [text_naming_people(body) if isinstance(body, TextWithPeople) else body for body in bodies]

        try:
            return BeingScope(store, lambda events: None).run(texts)
        finally:
            store.close()


def _play(plan: Plan, folder: Path) -> _MemoriesLeft:
    play_station(PeopleFollowingThePlan(plan), 2, _PLACES, folder=folder)
    return _MemoriesLeft(folder / "beings.sqlite")


def _meeting_called_to(plan: Plan, folder: Path) -> dict[str, list[str]]:
    """``plan`` を 2 巡り回し、人ごとに届いた、始まりの知らせ。"""
    memories = _play(plan, folder)
    return {name: [text for text in memories.told(name) if "。集会室に" in text] for name in EVERYONE}


def _called(how: str, gathering: str, caller: str, dead: dict[str, str]) -> dict[str, list[str]]:
    return {
        name: [f"{'あなた' if name == caller else caller}が{how}。{dead.get(name, gathering + _ONLY_TALK)}"]
        for name in EVERYONE
    }


@pytest.mark.parametrize(
    ("deaths", "gathering", "dead"),
    [
        ({}, "集会室に全員が集まった。", ()),
        (_KILL_MORI, "集会室に集まったが、モリの姿は無かった。", (_MORI,)),
        (_KILL_MORI_AND_SENA, "集会室に集まったが、モリ・セナの姿は無かった。", (_MORI, _SENA)),
    ],
    ids=["no_one_dead", "one_dead", "two_dead"],
)
def test_the_button_names_the_missing_to_all_but_the_dead(
    deaths: Plan, gathering: str, dead: tuple[str, ...], tmp_path: Path
) -> None:
    """ユラが 2 巡り目に緊急招集ボタンを押すと、生きている人全員に、そのとき死んでいる人の名前 (いなければ「集会室に全員が集まった。」) を入れた同じ知らせが 1 つ届く。既に死んでいる本人には、死者が 1 人でも 2 人でも「集会室に人が集まった。」までが届き、自分の名前も、ほかの死者の名前も、話すことと投票ができるという文も無い (#2689)。"""
    told = _meeting_called_to({**deaths, (2, _YURA): _PRESS}, tmp_path)

    assert told == _called("緊急招集をかけた", gathering, _YURA, dict.fromkeys(dead, "集会室に人が集まった。"))


@pytest.mark.parametrize(
    ("deaths", "missing", "dead"),
    [(_KILL_MORI, "モリ", (_MORI,)), (_KILL_MORI_AND_SENA, "モリ・セナ", (_MORI, _SENA))],
    ids=["only_the_one_reported", "one_more_not_found_yet"],
)
def test_reporting_a_body_names_everyone_dead_to_all_but_the_dead(
    deaths: Plan, missing: str, dead: tuple[str, ...], tmp_path: Path
) -> None:
    """ハギが 2 巡り目に物資庫のモリを知らせると、生きている人全員に、まだ見つかっていない死者も含めた名前が届き、死んでいる本人には「集会室に人が集まった。」までが届く。"""
    told = _meeting_called_to({**deaths, (2, _HAGI): _reports(_MORI)}, tmp_path)

    assert told == _called(
        "倒れている者を見つけたと知らせた",
        f"集会室に集まったが、{missing}の姿は無かった。",
        _HAGI,
        dict.fromkeys(dead, "集会室に人が集まった。"),
    )


def test_the_dead_never_read_their_own_name_among_the_missing(tmp_path: Path) -> None:
    """既に死んでいるモリとセナは、ボタンでの招集のあとの短期記憶のどこにも、誰かの「姿は無かった」を持たない。"""
    memories = _play({**_KILL_MORI_AND_SENA, (2, _YURA): _PRESS}, tmp_path)

    assert [text for name in (_MORI, _SENA) for text in memories.told(name) if "姿は無かった" in text] == []
    assert any("姿は無かった" in text for text in memories.told(_AOI))


def test_the_call_comes_after_the_sight_of_it_and_before_the_scene_and_the_stopped_freeze(tmp_path: Path) -> None:
    """燃料が凍っている間にハギがモリを知らせると、同じ物資庫にいたクゼには、知らせるところを見た文、始まりの知らせ、着いた集会室の場面、凍結が止まった知らせの順に届く。"""
    plan: Plan = {**_KILL_MORI, (1, _JIN): {"target": "制御端末", "how": "燃料を凍結させる"}}
    told = _play({**plan, (2, _HAGI): _reports(_MORI)}, tmp_path).told(_KUZE)

    reported = told.index("ハギが倒れているモリを見つけ、皆に知らせた。")
    assert told[reported : reported + 4] == [
        "ハギが倒れているモリを見つけ、皆に知らせた。",
        f"ハギが倒れている者を見つけたと知らせた。集会室に集まったが、モリの姿は無かった。{_ONLY_TALK}",
        "ここにはセナ、アオイ、ハギ、ユラ、ジン、サキがいる。",
        _STOPPED_BY_MEETING,
    ]
