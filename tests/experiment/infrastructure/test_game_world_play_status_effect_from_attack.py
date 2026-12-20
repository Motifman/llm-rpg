"""run の配線 (GameWorldPlay) を本番の部品で組んだとき、獣に噛まれて付いた状態がプロンプトに届き、見込みを引く乱数が、止めて続きから回しても通しで回した run と同じになることを保証する (D2651)。"""

from __future__ import annotations

from pathlib import Path

from tests.experiment.infrastructure.test_game_world_play_monsters_come_and_go import _play, _PromptsOfHaru
from tests.experiment.infrastructure.test_game_world_play_status_effects import _WAITS, _ByPerson, _line_of
from tests.game_world.support.swamp_at_night import SWAMP_AT_NIGHT, swamp_at_night

_BITTEN = "大蛇に襲われた。"
_BEGAN = "体の奥から熱がこみ上げてきた。"
_ENDED = "熱が引いた。"
_FEELS = "  毒: 体が熱い。"
_SEEN_AS = "    seen_as: 青ざめている\n"
_TREATS = """person_interactions:
  treat:
    display_label: 手当てする
    precondition:
      has_status_effect: { who: target, status_effect: venom }
      failure_text: 毒は回っていなかった。
    effect: { cure_status_effect: { who: target, status_effect: venom } }
    success_text: 手当てした。
    perceived_as:
      witness: { clear: "{actor}が{target}を手当てした。" }
      target: { clear: "{actor}が手当てしてくれた。" }
      sound: null
"""


def _swamp_with_venom(chance: float, ticks: int) -> str:
    added = f"add_status_effect: {{ status_effect: venom, ticks: {ticks}, chance: {chance} }}"
    return (
        SWAMP_AT_NIGHT.replace("damage: 5, every: 1", f"damage: 5, every: 1, {added}")
        + """status_effects:
  venom:
    name: 毒
    damage_per_tick: 2
    feels: 体が熱い。
    began_text: 体の奥から熱がこみ上げてきた。
    ended_text: 熱が引いた。
"""
    )


def _hp_line(prompt: str) -> str:
    lines = prompt.splitlines()
    return lines[lines.index("身体の状態:") + 1]


def test_bitten_haru_reads_the_bite_then_the_venom_and_it_outlasts_the_snake(tmp_path: Path) -> None:
    """夜 (tick 2-4) に大蛇に 3 回噛まれ、毎回 4 tick の毒が付くハルには、tick 2 のプロンプトで噛まれた文のあとに毒の始まりの文と症状の行が出る。大蛇の去った朝も症状は続き、最後に噛まれてから 4 tick 後の tick 8 に終わる。HP は噛まれた 15 と、tick 3 から 8 の毒 12 で 73 になる。"""
    haru = _PromptsOfHaru()

    _play(swamp_at_night(tmp_path, _swamp_with_venom(chance=1, ticks=4)), tmp_path, haru, rounds=10, resuming=False)

    assert [_FEELS in prompt for prompt in haru.prompts] == [False] * 2 + [True] * 6 + [False] * 2
    assert 0 < haru.prompts[2].index(_BITTEN) < haru.prompts[2].index(_BEGAN)
    last = haru.prompts[-1]
    assert (last.count(_BEGAN), last.count(_ENDED)) == (1, 1)
    assert "（73/100）" in _hp_line(last)


def test_resumed_run_draws_the_same_bites_as_an_unbroken_one(tmp_path: Path) -> None:
    """見込み 5 割で 2 tick の毒を、夜の途中の 3 巡りで止めて続きから 17 巡り回しても、通しで 20 巡り回した run と、どの巡りの HP も症状の行も同じになる。噛まれても毒の付かない巡りと、付く巡りの両方がある。"""
    scenario = swamp_at_night(tmp_path, _swamp_with_venom(chance=0.5, ticks=2))
    for files in ("unbroken", "stopped"):
        (tmp_path / files).mkdir()
    unbroken, stopped = _PromptsOfHaru(), _PromptsOfHaru()

    _play(scenario, tmp_path / "unbroken", unbroken, rounds=20, resuming=False)
    _play(scenario, tmp_path / "stopped", stopped, rounds=3, resuming=False)
    _play(scenario, tmp_path / "stopped", stopped, rounds=17, resuming=True)

    def body(prompts: list[str]) -> list[tuple[str, bool]]:
        return [(_hp_line(prompt), _FEELS in prompt) for prompt in prompts]

    assert body(stopped.prompts) == body(unbroken.prompts)
    at_night = {_FEELS in prompt for prompt in unbroken.prompts if '"大蛇" (健康、' in prompt}
    assert at_night == {True, False}


def test_bitten_mio_looks_pale_until_haru_treats_the_venom(tmp_path: Path) -> None:
    """夜の沼で大蛇に噛まれ、40 tick の毒が回ったミオは、同じ沼のハルから青ざめて見える。大蛇の去ったあと、立っているミオをハルが手当てすると、見え方と症状の行が消え、終わりの文が 1 回届き、HP は手当て前の 79 のまま減らない。"""
    scenario = _swamp_with_venom(chance=1, ticks=40).replace("spawn_spot: shore", "spawn_spot: swamp")
    choosing = _ByPerson({"ハル": [_WAITS] * 4 + [("interact", {"target": "ミオ", "how": "手当てする"})]})

    _play(swamp_at_night(tmp_path, scenario + _SEEN_AS + _TREATS), tmp_path, choosing, rounds=10, resuming=False)

    seen = [_line_of("ミオ", prompt) for prompt in choosing.prompts["ハル"]]
    assert seen[:2] == ['  - "ミオ"', '  - "ミオ" (青ざめている)']
    assert seen[-1] == '  - "ミオ"'
    felt = choosing.prompts["ミオ"]
    assert _FEELS in felt[1]
    last = felt[-1]
    assert 0 < last.index("ハルが手当てしてくれた。") < last.index(_ENDED)
    assert (last.count(_BEGAN), last.count(_ENDED)) == (1, 1)
    assert _FEELS not in last
    assert "（79/100）、前回 -2" in _hp_line(felt[-2])
    assert "（79/100）" in _hp_line(last)
