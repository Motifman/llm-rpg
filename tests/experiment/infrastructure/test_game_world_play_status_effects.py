from __future__ import annotations

import hashlib
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any, final

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_HARU = "ハル"
_MIO = "ミオ"
_VENOM = """\
status_effects:
  venom:
    name: 毒
    damage_per_tick: 2
    feels: 体が熱く、吐き気がする。
    began_text: 体の奥から熱と吐き気がこみ上げてきた。
    ended_text: 熱と吐き気が引いた。
    seen_as: 青ざめて、脂汗をかいている
  bleeding:
    name: 出血
    damage_per_tick: 1
    feels: 傷口から血が流れ続けている。
    began_text: 傷口から血が流れはじめた。
    ended_text: 血が止まった。
    seen_as: 傷口から血を流している

item_specs:
  antidote:
    name: 毒消し
    description: 1 回分の毒消し。
    interactions:
      drink:
        display_label: 飲む
        precondition:
          has_status_effect: { who: actor, status_effect: venom }
          failure_text: 毒は回っていなかった。
        effect:
          sequence:
            steps:
              - take_item: { who: actor, item_spec: antidote, count: 1 }
              - cure_status_effect: { who: actor, status_effect: venom }
        success_text: 毒消しを飲み干した。
        perceived_as:
          witness: { clear: "{actor}が毒消しを飲んだ。" }
          sound: null
  red_mushroom:
    name: 赤いきのこ
    description: 傘の赤いきのこ。
    use:
      sequence:
        steps:
          - take_item: { who: actor, item_spec: red_mushroom, count: 1 }
          - BEFORE
          - add_status_effect: { who: actor, status_effect: venom, ticks: 4 }
"""
_GIVES_ANTIDOTE = """\
person_interactions:
  give_antidote:
    display_label: 毒消しを飲ませる
    precondition:
      has_item: { who: actor, item_spec: antidote, count: 1 }
      failure_text: 毒消しを持っていなかった。
    effect:
      sequence:
        steps:
          - take_item: { who: actor, item_spec: antidote, count: 1 }
          - cure_status_effect: { who: target, status_effect: venom }
    success_text: 毒消しを飲ませた。
    perceived_as:
      witness: { clear: "{actor}が{target}に毒消しを飲ませた。" }
      target: { clear: "{actor}が毒消しを飲ませてくれた。" }
      sound: null
"""
_GAS = """\
happenings:
  venom_is_breathed:
    condition: { all_of: [{ tick_at_least: 1 }, { not: { tick_at_least: 4 } }] }
    once: false
    effect:
      for_everyone:
        people: { where: { is_at_spot: { who: each_person, spot: north_shaft_head } } }
        effect: { add_status_effect: { who: each_person, status_effect: venom, ticks: 2 } }

"""
_FAINTS_AND_WAKES = """\
happenings:
  faints_and_is_stung:
    condition: { tick_at_least: 1 }
    once: true
    effect:
      sequence:
        steps:
          - damage: { who: { named: haru }, amount: 100 }
          - add_status_effect: { who: { named: haru }, status_effect: venom, ticks: 2 }
  wakes_as_it_ends:
    condition: { tick_at_least: 3 }
    once: true
    effect: { revive: { who: { named: haru }, hp_rate: 0.5 } }

"""
_CURED_AS_IT_ENDS = """\
happenings:
  cured_as_it_ends:
    condition: { tick_at_least: 4 }
    once: true
    effect: { cure_status_effect: { who: { named: haru }, status_effect: venom } }

"""
_EATS = ("use_item", {"item": "赤いきのこ"})
_WAITS = ("wait", {})
_DRINKS = ("interact", {"target": "毒消し", "how": "飲む"})
_GIVES = ("interact", {"target": "ハル", "how": "毒消しを飲ませる"})
_BLEEDS_TOO = "add_status_effect: { who: actor, status_effect: bleeding, ticks: 20 }"
_BEGAN = "体の奥から熱と吐き気がこみ上げてきた。"
_ENDED = "熱と吐き気が引いた。"
_FEELS = "  毒: 体が熱く、吐き気がする。"


@final
class _ByPerson(ActionChoosingCompletion):
    """人ごとに、書かれた手を順に選び、尽きたら待つ。届いたプロンプトを人ごとに残す。"""

    def __init__(self, moves: Mapping[str, list[tuple[str, dict[str, str]]]]) -> None:
        self._moves = {name: list(of_person) for name, of_person in moves.items()}
        self.prompts: dict[str, list[str]] = {_HARU: [], _MIO: [], "ゲン": [], "サヨ": []}

    def choose_action(
        self, messages: list[dict[str, str]], tools: list[dict[str, Any]], *, reasoning_off: bool
    ) -> ActionChoosingReply:
        (person,) = (name for name in self.prompts if f"あなたは{name}" in messages[0]["content"])
        self.prompts[person].append(messages[-1]["content"])
        left = self._moves.get(person, [])
        tool_name, arguments = left.pop(0) if left else _WAITS
        calls = sum(map(len, self.prompts.values()))
        return ActionChoosingReply(
            tool_call=ToolCallReply(tool_name=tool_name, arguments=dict(arguments), call_id=f"call_{calls}")
        )


def _play(
    root: Path,
    choosing: _ByPerson,
    rounds: int,
    before: str = "no_effect",
    happening: str = "",
    resuming: bool = False,
) -> None:
    shutil.copytree(_SCENARIOS / "common", root / "common", dirs_exist_ok=True)
    mine = (_SCENARIOS / "mine_village_v2.yaml").read_text(encoding="utf-8")
    status_effects, item_specs = _VENOM.replace("BEFORE", before).split("\nitem_specs:\n")
    for old, new in (
        ("\nstatus_effects:\n", f"\n{status_effects}"),
        ("\nitem_specs:\n", f"\nitem_specs:\n{item_specs}"),
        ("initial_items: [lamp, fuel_can, lamp_oil, lamp_oil]", "initial_items: [red_mushroom, lamp, antidote]"),
        ("initial_items: [lamp, lamp_oil, lamp_oil]", "initial_items: [lamp, antidote]"),
        ("person_interactions:\n", _GIVES_ANTIDOTE),
        *([("happenings:\n", happening)] if happening else []),
    ):
        assert mine.count(old) == 1
        mine = mine.replace(old, new)
    scenario = root / "mine_with_venom.yaml"
    scenario.write_text(mine, encoding="utf-8")
    GameWorldPlay(
        scenario_path=scenario,
        scenario=load_scenario(scenario),
        scenario_hash=hashlib.sha256(scenario.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=choosing,
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=rounds,
        turns_at_once=False,
        world_path=root / "world.sqlite",
        beings_path=root / "beings.sqlite",
        resuming=resuming,
    ).play()


def _body_of(prompt: str) -> list[str]:
    lines = prompt.splitlines()
    start = lines.index("身体の状態:")
    return lines[start + 1 : lines.index("", start)]


def _line_of(person: str, prompt: str) -> str:
    (line,) = (line for line in prompt.splitlines() if line.startswith(f'  - "{person}"'))
    return line


class TestGameWorldPlayWithStatusEffects:
    """GameWorldPlay の run の配線で、付いた状態が毎 tick 痛手を与え、期限で終わり、本人に始まりと症状と終わりが届くことを保証する (#2014)。"""

    def test_eater_feels_the_venom_hurts_every_tick_and_is_told_only_of_its_beginning_and_end(
        self, tmp_path: Path
    ) -> None:
        """ハルが 4 tick 続く毎 tick 2 の毒を食べると、かかっているあいだのプロンプトに症状の行が出て、HP は 100 から 92 で止まる。始まりと終わりの知らせは 1 回ずつで、終わったあとに症状の行は無い。"""
        choosing = _ByPerson({_HARU: [_EATS]})

        _play(tmp_path, choosing, rounds=7)

        first, *rest = choosing.prompts[_HARU]
        last = rest[-1]
        assert _FEELS not in first
        assert _FEELS in _body_of(rest[0])
        assert _BEGAN in rest[0] and _ENDED not in rest[0]
        assert (last.count(_BEGAN), last.count(_ENDED)) == (1, 1)
        assert last.index(_BEGAN) < last.index(_ENDED)
        assert _FEELS not in last
        assert any("（92/100）" in line for line in _body_of(last))

    def test_bystander_is_told_of_the_act_but_not_of_what_the_eater_feels(self, tmp_path: Path) -> None:
        """そばのミオには、ハルがきのこを使ったことは届くが、ハルの症状も、始まりと終わりの知らせも届かない。"""
        choosing = _ByPerson({_HARU: [_EATS]})

        _play(tmp_path, choosing, rounds=7)

        seen = choosing.prompts[_MIO][-1]
        assert "赤いきのこを使った。" in seen
        for text in (_BEGAN, _ENDED, _FEELS):
            assert text not in seen

    def test_breathing_it_every_tick_is_told_once(self, tmp_path: Path) -> None:
        """その場にいる人へ tick 1 から 3 まで毎 tick、2 tick の状態を付け直す世界では、ミオに始まりと終わりの知らせが 1 回ずつだけ届き、最後に付いた tick 3 から 2 tick 後の tick 5 まで、合わせて 4 回痛む。"""
        choosing = _ByPerson({})

        _play(tmp_path, choosing, rounds=7, happening=_GAS)

        last = choosing.prompts[_MIO][-1]
        assert (last.count(_BEGAN), last.count(_ENDED)) == (1, 1)
        assert any("（92/100）" in line for line in _body_of(last))

    def test_eater_felled_by_the_same_act_is_not_refused_and_hears_nothing_of_it(self, tmp_path: Path) -> None:
        """食べると痛手 100 で倒れ、続けて毒が付く行為は断られず、ミオには使ったことと倒れたことが届く。倒れたハルには次の手番が来ない。"""
        choosing = _ByPerson({_HARU: [_EATS]})

        _play(tmp_path, choosing, rounds=3, before="damage: { who: actor, amount: 100 }")

        seen = choosing.prompts[_MIO][-1]
        assert 0 < seen.find("赤いきのこを使った。") < seen.find("ハルが倒れ、動かなくなった。")
        assert len(choosing.prompts[_HARU]) == 1

    def test_woken_at_the_tick_it_ended_the_person_hears_neither_text(self, tmp_path: Path) -> None:
        """気を失っているあいだに毒が付いて終わり、終わった tick に起こされたハルには、目が覚めたことだけが届き、毒の始まりも終わりも届かない。"""
        choosing = _ByPerson({})

        _play(tmp_path, choosing, rounds=5, happening=_FAINTS_AND_WAKES)

        last = choosing.prompts[_HARU][-1]
        assert "目が覚めた。" in last
        for text in (_BEGAN, _ENDED, _FEELS):
            assert text not in last

    def test_eater_killed_by_the_same_act_is_not_refused(self, tmp_path: Path) -> None:
        """食べるとその場で死に、続けて毒が付く行為は断られず、ミオには使ったことと息絶えたことが届く。"""
        choosing = _ByPerson({_HARU: [_EATS]})

        _play(tmp_path, choosing, rounds=3, before="kill: { who: actor }")

        seen = choosing.prompts[_MIO][-1]
        assert 0 < seen.find("赤いきのこを使った。") < seen.find("ハルが倒れ、そのまま息絶えた。")


class TestGameWorldPlayCuresStatusEffects:
    """GameWorldPlay の run の配線で、状態がそばの人から見え、手当てで終わると痛手も見え方も消えることを保証する (D2014-2)。"""

    def test_drinking_the_antidote_stops_the_venom_and_its_look(self, tmp_path: Path) -> None:
        """tick 0 に毒を食べたハルが次の手番に毒消しを飲むと、HP は飲むまでの 2 tick ぶん減った 96 で、毒の期限だった tick 4 にも止まったまま、症状の行が消え、終わりの文が 1 回届く。ミオから見たハルの行には、かかっているあいだだけ見え方が付く。残りの長さはどこにも出ない。"""
        choosing = _ByPerson({_HARU: [_EATS, _DRINKS]})

        _play(tmp_path, choosing, rounds=5)

        _, sick, last = choosing.prompts[_HARU]
        assert _body_of(sick)[-1] == _FEELS
        assert _FEELS not in last
        assert last.count(_ENDED) == 1
        assert any("（96/100）" in line for line in _body_of(last))
        assert '  - "毒消し"' not in last
        seen = [_line_of(_HARU, prompt) for prompt in choosing.prompts[_MIO]]
        assert seen[0] == '  - "ハル"'
        assert seen[1] == '  - "ハル" (青ざめて、脂汗をかいている)'
        assert seen[-1] == '  - "ハル"'

    def test_one_of_two_is_cured_and_the_other_keeps_hurting(self, tmp_path: Path) -> None:
        """毒と出血にかかったハルが毒消しを飲むと、毒の行と見え方だけが消え、出血の行と見え方が残り、あとの 2 tick は出血の 1 ずつだけ痛む。"""
        choosing = _ByPerson({_HARU: [_EATS, _DRINKS]})

        _play(tmp_path, choosing, rounds=5, before=_BLEEDS_TOO)

        _, sick, cured = choosing.prompts[_HARU]
        bleeds = "  出血: 傷口から血が流れ続けている。"
        assert _body_of(sick)[-2:] == [bleeds, _FEELS]
        assert _body_of(cured)[-1] == bleeds
        assert any("（92/100）、前回 -2" in line for line in _body_of(cured))
        seen = [_line_of(_HARU, prompt) for prompt in choosing.prompts[_MIO]]
        assert seen[1] == '  - "ハル" (傷口から血を流している) (青ざめて、脂汗をかいている)'
        assert seen[-1] == '  - "ハル" (傷口から血を流している)'

    def test_one_cured_by_another_is_told_of_the_hand_and_of_the_end(self, tmp_path: Path) -> None:
        """ミオがハルに毒消しを飲ませると、ハルには飲ませてくれたことと、毒が引いたことの両方が、この順に届く。"""
        choosing = _ByPerson({_HARU: [_EATS], _MIO: [_GIVES]})

        _play(tmp_path, choosing, rounds=3)

        last = choosing.prompts[_HARU][-1]
        assert 0 < last.find("ミオが毒消しを飲ませてくれた。") < last.find(_ENDED)
        assert _FEELS not in last

    def test_giving_it_to_someone_unaffected_is_not_refused(self, tmp_path: Path) -> None:
        """毒にかかっていないハルにミオが毒消しを飲ませても断られず、ハルに毒の終わりの文は届かない。"""
        choosing = _ByPerson({_MIO: [_GIVES]})

        _play(tmp_path, choosing, rounds=2)

        last = choosing.prompts[_HARU][-1]
        assert "ミオが毒消しを飲ませてくれた。" in last
        assert _ENDED not in last

    def test_unaffected_person_keeps_the_antidote(self, tmp_path: Path) -> None:
        """毒にかかっていないハルが毒消しを飲もうとすると断られ、毒消しは手元に残る。"""
        choosing = _ByPerson({_HARU: [_DRINKS]})

        _play(tmp_path, choosing, rounds=2)

        last = choosing.prompts[_HARU][-1]
        assert "毒は回っていなかった。" in last
        assert '  - "毒消し"' in last

    def test_cured_at_the_tick_it_ended_the_person_is_told_once(self, tmp_path: Path) -> None:
        """tick 4 で期限の来る毒を、同じ tick の出来事が治しても、run は続き、終わりの文は 1 回だけ届く。"""
        choosing = _ByPerson({_HARU: [_EATS]})

        _play(tmp_path, choosing, rounds=7, happening=_CURED_AS_IT_ENDS)

        last = choosing.prompts[_HARU][-1]
        assert last.count(_ENDED) == 1
        assert any("（92/100）" in line for line in _body_of(last))

    def test_stopped_and_resumed_the_look_stays_and_the_cure_works(self, tmp_path: Path) -> None:
        """毒にかかったところで止めて再開しても、ミオにはハルの見え方が出たままで、毒消しを飲むと見え方が消える。"""
        _play(tmp_path, _ByPerson({_HARU: [_EATS], _MIO: [_DRINKS]}), rounds=1)
        choosing = _ByPerson({_HARU: [_DRINKS], _MIO: [_DRINKS]})

        _play(tmp_path, choosing, rounds=4, resuming=True)

        seen = [_line_of(_HARU, prompt) for prompt in choosing.prompts[_MIO]]
        assert seen[0] == '  - "ハル" (青ざめて、脂汗をかいている)'
        assert seen[-1] == '  - "ハル"'
        assert choosing.prompts[_HARU][-1].count(_ENDED) == 1
