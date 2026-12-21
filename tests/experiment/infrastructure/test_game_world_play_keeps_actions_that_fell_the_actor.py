from __future__ import annotations

import hashlib
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any, final

import pytest

from ai_rpg_world.being.application.choose_action import (
    ActionChoosingCompletion,
    ActionChoosingReply,
    ToolCallReply,
)
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldPlayResult, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.game_world.domain.action.interaction_attempts import ObjectInteractionAttempt
from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.effect.world_aggregates import WorldAggregates
from ai_rpg_world.game_world.domain.exception.effect_exception import EffectBeginningNotMarkedException
from ai_rpg_world.game_world.domain.value_object import Ticks
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_HARU = "ハル"
_MIO = "ミオ"
_SHAFT_HEAD = (
    "    atmosphere: { lighting: bright, outdoor: true, temperature: cold,"
    " ambient_sound: 竪坑の底から吹き上がる冷たい風の音 }\n"
)
_SLIPPERY_ROCK = """\
    objects:
      slippery_rock:
        name: 滑る岩
        description: 氷の張った大きな岩。
        looks:
          - { when: { flag_is_raised: ice_broken }, text: 氷が割れ落ちている }
          - { when: { not: { flag_is_raised: ice_broken } }, text: 厚い氷が張っている }
        interactions:
          climb:
            display_label: 岩を登る
            duration: 5
            precondition: { not: { flag_is_raised: ice_broken }, failure_text: 氷はもう割れ落ちていた。 }
            effect:
              sequence:
                steps:
EFFECTS
                  - raise_flag: ice_broken
            success_text: 岩に手を掛けて登ったが、足を滑らせ、氷ごと転げ落ちた。
            perceived_as:
              witness: { clear: "{actor}が岩から氷ごと転げ落ちた。" }
              sound: null
"""
_FALLS = "                  - damage: { who: actor, amount: 100 }"
_DIES = "                  - kill: { who: actor }"
_CLIMBS = ("interact", {"target": "滑る岩", "how": "岩を登る"})
_TENDS = ("tend_to_player", {"target": _HARU})
_WAITS = ("wait", {})

_RESULT = "岩に手を掛けて登ったが、足を滑らせ、氷ごと転げ落ちた。"
_REFUSED = "その人は倒れているか、もう息をしていなかった。"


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


def _mine() -> str:
    return (_SCENARIOS / "mine_village_v2.yaml").read_text(encoding="utf-8")


def _replaced_once(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1
    return text.replace(old, new)


def _mine_with_slippery_rock(effects: str) -> str:
    with_rock = _replaced_once(_mine(), _SHAFT_HEAD, _SHAFT_HEAD + _SLIPPERY_ROCK.replace("EFFECTS", effects))
    return with_rock.replace("flags:\n", "flags:\n  ice_broken: {}\n", 1)


def _play(root: Path, effects: str, choosing: _ByPerson, rounds: int) -> GameWorldPlayResult:
    return _play_scenario(root, _mine_with_slippery_rock(effects), choosing, rounds)


def _play_scenario(root: Path, text: str, choosing: _ByPerson, rounds: int) -> GameWorldPlayResult:
    shutil.copytree(_SCENARIOS / "common", root / "common")
    scenario = root / "changed_mine.yaml"
    scenario.write_text(text, encoding="utf-8")
    return GameWorldPlay(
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
    ).play()


class TestGameWorldPlayKeepsActionsThatFellTheActor:
    """GameWorldPlay の run の配線で、行為の効果で行った本人が気を失うか死んでも、行為が断られずに確定し、起きたことが周りの人と本人に届くことを保証する (#2601)。"""

    @pytest.mark.parametrize(
        ("effects", "fall"),
        [(_FALLS, "ハルが倒れ、動かなくなった。"), (_DIES, "ハルが倒れ、そのまま息絶えた。")],
        ids=["falls", "dies_on_the_spot"],
    )
    def test_the_rest_of_the_effect_happens_and_the_witness_sees_the_act_then_the_fall(
        self, tmp_path: Path, effects: str, fall: str
    ) -> None:
        """竪坑口でハルが HP を全部失う (またはその場で死ぬ) 滑る岩を登ると、断られた行為は無く、そばのミオの次のプロンプトに、転げ落ちた文、倒れた文の順で届き、岩の氷は割れ落ちている。ハルには次の手番が来ない。"""
        choosing = _ByPerson({_HARU: [_CLIMBS]})

        result = _play(tmp_path, effects, choosing, rounds=2)

        seen = choosing.prompts[_MIO][-1]
        assert result.refused_actions == {}
        assert 0 < seen.find("ハルが岩から氷ごと転げ落ちた。") < seen.find(fall)
        assert "氷が割れ落ちている" in seen
        assert len(choosing.prompts[_HARU]) == 1

    def test_the_actor_wakes_remembering_what_the_action_did(self, tmp_path: Path) -> None:
        """岩を登って気を失ったハルをミオが介抱すると、起きたハルのプロンプトに、登った行動の結果、目が覚めたことの順で残り、断りの文は無い。岩を登る行為は 5 tick かかるが、起きたハルはもう登っている途中ではなく、「いましていること」は出ず、次の行為も断られない。"""
        choosing = _ByPerson({_HARU: [_CLIMBS], _MIO: [_TENDS]})

        result = _play(tmp_path, _FALLS, choosing, rounds=2)

        assert len(choosing.prompts[_HARU]) == 2
        woken = choosing.prompts[_HARU][-1]
        assert 0 < woken.find(_RESULT) < woken.find("目が覚めた。")
        assert _REFUSED not in woken
        assert "いましていること" not in woken
        assert result.refused_actions == {}


_FOOD_EFFECT = "          - satisfy_hunger: { who: actor, amount: 40 }"
_POISONED_FOOD_EFFECT = "          - damage: { who: actor, amount: 100 }\n" + _FOOD_EFFECT
_BLOW = "effect: { damage: { who: target, amount: 10 } }"
_FELLING_BLOW = """effect:
      sequence:
        steps:
          - damage: { who: target, amount: 100 }
          - satisfy_hunger: { who: target, amount: 40 }
          - heal: { who: target, amount: 5 }"""
_HARU_STARTS_WITH = "initial_items: [lamp, fuel_can"


class TestGameWorldPlaySkipsBodyEffectsOnPeopleWhoFellMidway:
    """GameWorldPlay の run の配線で、1 つの行為の途中で倒れた人への続く体への効果が飛ばされ、行為が起きたこととして確定し、飛ばした効果の文が誰にも届かないことを保証する (#2604)。"""

    def test_eating_poison_fells_the_eater_and_is_not_refused(self, tmp_path: Path) -> None:
        """痛手 100 → 満腹の順に書いた毒の保存食をハルが食べると、断られず、そばのミオに食べた文と倒れた文が届き、保存食は無くなる。介抱されて起きたハルにも断りの文は無く、空腹は時間の分だけ進んでいる。"""
        text = _replaced_once(_mine(), _HARU_STARTS_WITH, _HARU_STARTS_WITH + ", preserved_food")
        choosing = _ByPerson({_HARU: [("use_item", {"item": "保存食"})], _MIO: [_WAITS, _TENDS]})

        result = _play_scenario(tmp_path, _replaced_once(text, _FOOD_EFFECT, _POISONED_FOOD_EFFECT), choosing, rounds=3)

        assert result.refused_actions == {}
        seen = choosing.prompts[_MIO][1]
        assert 0 < seen.find("ハルが保存食を使った。") < seen.find("ハルが倒れ、動かなくなった。")
        (fallen,) = (line for line in seen.splitlines() if '"ハル" (倒れて動かない)' in line)
        assert "保存食" not in fallen
        woken = choosing.prompts[_HARU][-1]
        assert "目が覚めた。" in woken
        assert _REFUSED not in woken
        assert "空腹: 問題なし（1/100）、前回 +1" in woken

    def test_blow_that_fells_the_target_is_not_refused(self, tmp_path: Path) -> None:
        """殴ると相手に痛手 100 → 満腹 → 回復が当たる世界でハルがミオを殴ると、殴る行為は断られず、ハルの次のプロンプトにミオが倒れた文が届き。"""
        choosing = _ByPerson({_HARU: [("interact", {"target": _MIO, "how": "殴りかかる"})]})

        result = _play_scenario(tmp_path, _replaced_once(_mine(), _BLOW, _FELLING_BLOW), choosing, rounds=3)

        assert "INTERACT_WITH_PERSON" not in {kind for kind, _ in result.refused_actions}
        assert "ミオが倒れ、動かなくなった。" in choosing.prompts[_HARU][-1]

    def test_kill_after_the_fall_reaches_the_witness_as_fall_then_death(self, tmp_path: Path) -> None:
        """岩を登って痛手で倒れ、続く kill で死ぬと、そばのミオに、転げ落ちた、倒れた、息絶えた、の順で届く。"""
        choosing = _ByPerson({_HARU: [_CLIMBS]})

        result = _play(tmp_path, _FALLS + "\n" + _DIES, choosing, rounds=2)

        seen = choosing.prompts[_MIO][-1]
        assert result.refused_actions == {}
        assert (
            0
            < seen.find("ハルが岩から氷ごと転げ落ちた。")
            < seen.find("ハルが倒れ、動かなくなった。")
            < seen.find("ハルが倒れ、そのまま息絶えた。")
        )

    def test_revive_between_lets_the_actor_take_the_next_turn(self, tmp_path: Path) -> None:
        """痛手で倒れる → 5 割で起こす → 10 回復、と並ぶ岩をハルが登ると、断られず、次の手番のハルの体は HP 60 になっている。"""
        choosing = _ByPerson({_HARU: [_CLIMBS]})
        effects = "\n".join(
            [
                _FALLS,
                "                  - revive: { who: actor, hp_rate: 0.5 }",
                "                  - heal: { who: actor, amount: 10 }",
            ]
        )

        result = _play(tmp_path, effects, choosing, rounds=7)

        assert result.refused_actions == {}
        assert "60/100" in choosing.prompts[_HARU][-1]

    def test_entrance_that_forgets_to_mark_the_beginning_stops_the_run(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """物への操作が効果の始まりを区切り忘れた世界で、ハルが痛手 5 の岩を登ると、行為の断りにはならず、EffectBeginningNotMarkedException で run が止まる。"""

        def take_effect_without_marking(
            attempt: ObjectInteractionAttempt, design: WorldDesign, facts: WorldFacts, world: WorldAggregates
        ) -> Ticks:
            attempt.interaction.effect.apply(facts, world, attempt)
            return Ticks(1)

        monkeypatch.setattr(ObjectInteractionAttempt, "take_effect", take_effect_without_marking)

        with pytest.raises(EffectBeginningNotMarkedException):
            _play(tmp_path, _FALLS.replace("100", "5"), _ByPerson({_HARU: [_CLIMBS]}), rounds=2)
