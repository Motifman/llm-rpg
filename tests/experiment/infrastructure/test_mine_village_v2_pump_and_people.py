"""run の配線 (GameWorldPlay) で、廃坑の山村のポンプと、人に向けた操作の断り方を、写したシナリオで確かめる (#2661、#2689)。"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from tests.experiment.infrastructure.test_game_world_play_monsters_come_and_go import _play
from tests.experiment.infrastructure.test_game_world_play_status_effects import _ByPerson

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_STRIKE, _PICK, _LOOT = "殴りかかる", "荷から何かを抜き取る", "倒れた相手の持ち物を奪う"
_PUMPED = "スイッチを入れると、ポンプが低く唸りはじめた。"
_STILL_PUMPING = "ポンプはもう唸りを上げて動いていた。"
_SAYO_DIES = "kill: { who: { named: sayo } }"
_SAYO_FALLS = "damage: { who: { named: sayo }, amount: 100 }"

Move = tuple[str, dict[str, str]]


def _toward_sayo(how: str, item: str | None = None) -> Move:
    return ("interact", {"target": "サヨ", "how": how, **({} if item is None else {"details": {"item": item}})})  # type: ignore[dict-item]


def _mine(root: Path, everyone_at: str, *replacements: tuple[str, str], at_tick_2: str | None = None) -> Path:
    """4 人が、明るくした ``everyone_at`` から始まる写し。``at_tick_2`` の効果が、時刻 2 に 1 度だけ起きる。"""
    shutil.copytree(_SCENARIOS / "common", root / "common")
    mine = (_SCENARIOS / "mine_village_v2.yaml").read_text(encoding="utf-8")
    mine = re.sub(r"spawn_spot: \w+", f"spawn_spot: {everyone_at}", mine)
    mine, lit = re.subn(rf"(\n  {everyone_at}:\n(?:    .*\n)*?    atmosphere: {{ lighting: )\w+", r"\g<1>bright", mine)
    assert lit == 1
    happening = (
        ""
        if at_tick_2 is None
        else f"  sudden:\n    condition: {{ tick_at_least: 2 }}\n    once: true\n    effect: {{ {at_tick_2} }}\n"
    )
    for old, new in (*replacements, ("\nhappenings:\n", f"\nhappenings:\n{happening}")):
        assert mine.count(old) == 1, old
        mine = mine.replace(old, new)
    path = root / "mine.yaml"
    path.write_text(mine, encoding="utf-8")
    return path


def _prompts_of_gen(
    root: Path, scenario: Path, moves: dict[str, list[Move]], rounds: int, *, turns_at_once: bool = False
) -> list[str]:
    choosing = _ByPerson(moves)
    _play(scenario, root, choosing, rounds, resuming=False, turns_at_once=turns_at_once)
    return choosing.prompts["ゲン"]


def _offered_toward_sayo(prompt: str) -> set[str]:
    """【選べる操作】のサヨの行に並ぶ操作。行が無ければ空。"""
    row = re.search(r'^"サヨ": (.+)$', prompt, re.MULTILINE)
    return set() if row is None else set(re.findall(r'"([^"]+)"', row.group(1)))


def _waiting_toward_sayo(prompt: str) -> set[str]:
    """【選べる操作】のサヨの行で「(まだできない)」と付く操作。"""
    row = re.search(r'^"サヨ": (.+)$', prompt, re.MULTILINE)
    return set() if row is None else set(re.findall(r'"([^"]+)" \(まだできない\)', row.group(1)))


class TestPump:
    """廃坑の山村の排水ポンプが、1 tick に 1 回だけ燃料を使うことを保証する。"""

    def _pumped_by(self, root: Path, moves: dict[str, list[Move]], rounds: int) -> dict[str, str]:
        scenario = _mine(
            root,
            "machine_room",
            ("  generator_running: {}", "  generator_running: { initially_raised: true }"),
            ("fuel: { kind: count, initial: 0 }", "fuel: { kind: count, initial: 5 }"),
        )
        choosing = _ByPerson(moves)
        _play(scenario, root, choosing, rounds, resuming=False, turns_at_once=False)
        return {person: prompts[-1] for person, prompts in choosing.prompts.items()}

    def test_second_person_in_the_same_tick_is_refused_and_burns_no_fuel(self, tmp_path: Path) -> None:
        """燃料 5 で同じ巡りにハルとミオがポンプを動かすと、ハルだけが動かせて燃料は 4 になり、ミオは「もう動いていた」と断られる。"""
        pump: Move = ("interact", {"target": "排水ポンプ", "how": "排水ポンプを動かす"})

        last = self._pumped_by(tmp_path, {"ハル": [pump], "ミオ": [pump]}, rounds=4)

        assert _PUMPED in last["ハル"] and _STILL_PUMPING not in last["ハル"]
        assert _STILL_PUMPING in last["ミオ"] and _PUMPED not in last["ミオ"]
        assert "燃料計の針は4つ目の目盛りを指している" in last["ミオ"]

    def test_one_person_can_run_it_again_on_their_next_turn(self, tmp_path: Path) -> None:
        """ハルが続けて 2 回動かすと、2 回とも動き、燃料は 5 から 3 になる。"""
        pump: Move = ("interact", {"target": "排水ポンプ", "how": "排水ポンプを動かす"})

        last = self._pumped_by(tmp_path, {"ハル": [pump, pump]}, rounds=6)

        assert last["ハル"].count(_PUMPED) == 2
        assert "燃料計の針は3つ目の目盛りを指している" in last["ハル"]


class TestActsOnPeople:
    """廃坑の山村の人に向けた操作が、効く相手にだけ並び、効かない相手に選ぶと理由を返して断ることを保証する。"""

    @pytest.mark.parametrize("how", [_STRIKE, _PICK], ids=["strike", "pickpocket"])
    def test_the_dead_can_only_be_robbed(self, tmp_path: Path, how: str) -> None:
        """亡くなったサヨには「持ち物を奪う」だけが並ぶ。殴る・抜き取るを名前で選ぶと「もう息をしていなかった」と断られ、品物は動かない。"""
        scenario = _mine(tmp_path, "assembly_hall", at_tick_2=_SAYO_DIES)

        alive, *later = _prompts_of_gen(
            tmp_path, scenario, {"ゲン": [("wait", {}), *[_toward_sayo(how)] * 2]}, rounds=8
        )

        assert _offered_toward_sayo(alive) == {_STRIKE, _PICK}
        dead = [prompt for prompt in later if '"サヨ" (死亡している)' in prompt]
        assert {frozenset(_offered_toward_sayo(prompt)) for prompt in dead} == {frozenset({_LOOT})}
        assert f"「サヨ」に「{how}」は、いまできなかった。相手はもう息をしていなかった。" in dead[-1]
        assert '"サヨ" (死亡している) 持ち物: カンテラ、カンテラの油、カンテラの油、カンテラの油' in dead[-1]

    @pytest.mark.parametrize("turns_at_once", [True, False], ids=["at_once", "one_by_one"])
    @pytest.mark.parametrize(
        ("how", "refused"),
        [
            (_STRIKE, "まだ息が整わず、続けて殴りかかれなかった。"),
            (_PICK, "まだ次に手を伸ばす間が無かった。"),
        ],
        ids=["strike", "pickpocket"],
    )
    def test_act_is_marked_until_it_can_be_done_again(
        self, tmp_path: Path, how: str, refused: str, turns_at_once: bool
    ) -> None:
        """サヨを殴る (抜き取る) と、3 tick 経つまでその操作だけに「(まだできない)」と付き、選べば理由だけで断られる。経てば印が取れる (#2702)。"""
        other = _PICK if how == _STRIKE else _STRIKE
        scenario = _mine(tmp_path, "assembly_hall")

        before, resting, *later = _prompts_of_gen(
            tmp_path,
            scenario,
            {"ゲン": [_toward_sayo(how), _toward_sayo(how)]},
            rounds=8,
            turns_at_once=turns_at_once,
        )

        assert {frozenset(_offered_toward_sayo(prompt)) for prompt in (before, resting, later[-1])} == {
            frozenset({how, other})
        }
        assert [_waiting_toward_sayo(prompt) for prompt in (before, resting, later[-1])] == [set(), {how}, set()]
        assert refused in later[-1] and f"「{how}」は、いまできなかった" not in later[-1]

    def test_robbing_the_fallen_waits_three_ticks_before_the_next(self, tmp_path: Path) -> None:
        """倒れたサヨから奪ったすぐあとは、奪う操作に「(まだできない)」と付き、選んでも「まだ手が離せなかった」と断られる。3 tick 経てば印が取れる (#2702)。"""
        scenario = _mine(tmp_path, "assembly_hall", at_tick_2=_SAYO_FALLS)
        rob = _toward_sayo(_LOOT, "カンテラの油")

        prompts = _prompts_of_gen(tmp_path, scenario, {"ゲン": [("wait", {}), rob, rob]}, rounds=10)

        fallen = [prompt for prompt in prompts if '"サヨ" (倒れて動かない)' in prompt]
        first, resting, *later = [(_offered_toward_sayo(p), _waiting_toward_sayo(p)) for p in fallen]
        assert (first, resting, later[-1]) == (({_LOOT}, set()), ({_LOOT}, {_LOOT}), ({_LOOT}, set()))
        assert "まだ手が離せなかった。" in fallen[-1]
        assert "持ち物: カンテラ、カンテラの油、カンテラの油\n" in fallen[-1]

    @pytest.mark.parametrize(
        ("at_tick_2", "how", "item"),
        [(None, _PICK, None), (_SAYO_FALLS, _LOOT, "カンテラの油")],
        ids=["standing", "fallen"],
    )
    def test_nothing_is_taken_from_someone_in_the_cage(
        self, tmp_path: Path, at_tick_2: str | None, how: str, item: str | None
    ) -> None:
        """籠に乗り込んだサヨからは、立っていても倒れていても、籠の外のゲンは品物を取れず、「籠の中の相手には手が届かなかった」と断られる。"""
        scenario = _mine(tmp_path, "lift_landing", at_tick_2=at_tick_2)
        take = _toward_sayo(how, item)

        last = _prompts_of_gen(
            tmp_path,
            scenario,
            {"サヨ": [("set_sub_location", {"move": "籠に乗り込む"})], "ゲン": [("wait", {}), ("wait", {}), take]},
            rounds=8,
        )[-1]

        assert how not in _offered_toward_sayo(last)
        assert "籠の中の相手には手が届かなかった。" in last
        assert "を手に入れた。" not in last
