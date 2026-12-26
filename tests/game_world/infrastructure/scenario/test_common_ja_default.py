from __future__ import annotations

import importlib
import pkgutil
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from ai_rpg_world.game_world.domain import exception as game_world_exception
from ai_rpg_world.game_world.domain.action.common_rule_refusal import CommonRuleRefusalKind
from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.connectives import AllOfCondition
from ai_rpg_world.game_world.domain.declaration.verb.sound_declaration import SoundDeclaration
from ai_rpg_world.game_world.domain.exception.game_world_exception import GameWorldDomainException, WorldRefusal
from ai_rpg_world.game_world.domain.exception.world_design_exception import WorldDesignFlawsException
from ai_rpg_world.game_world.domain.monster import Resting
from ai_rpg_world.game_world.domain.people import Unidentified
from ai_rpg_world.game_world.domain.people._person_placeholders import person_placeholders_in
from ai_rpg_world.game_world.domain.perception import NoTarget
from ai_rpg_world.game_world.domain.perception.salience import Background, Notable
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.sound.loudness import Loudness
from ai_rpg_world.game_world.domain.value_object import Capacity, Damage, HitPoints, PersonId, SpotId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario, load_scenario
from ai_rpg_world.game_world.infrastructure.scenario.yaml_document import read_yaml_document

_COMMON = Path(__file__).parents[4] / "data" / "scenarios" / "common" / "ja_default.yaml"

_PEOPLE = frozenset({"actor", "target", "chosen_by_group", "each_person"})
_BUILT_IN_ACTIONS = frozenset(
    {
        ActionKind.TRAVEL,
        ActionKind.LISTEN,
        ActionKind.WAIT,
        ActionKind.TEND,
        ActionKind.HAND_OVER,
        ActionKind.PICK_UP,
        ActionKind.DROP,
        ActionKind.SEARCH,
        ActionKind.USE_ITEM,
        ActionKind.HOLD,
        ActionKind.PUT_AWAY,
        ActionKind.CAST_BALLOT,
        ActionKind.INTRODUCE_SELF,
        ActionKind.ATTACK_MONSTER,
    }
)

_SMALLEST_SCENARIO = """
includes: [common/ja_default.yaml]
introduction:
  title: 坑道
  text: 坑道の奥で目を覚ました。
  premises: 外へ出る。
spots:
  tunnel:
    name: 坑道
    description: 狭い坑道。
    atmosphere: { lighting: dark }
characters:
  haru: { appearance: 年かさの男, spawn_spot: tunnel, known_facts: 坑道は暗い。, objective: 外へ出る。, being: { name: ハル } }
ending:
  ends_when: all_outcomes_decided
time:
  day_night: null
  weather: null
"""


def _common() -> dict[object, object]:
    document = read_yaml_document(_COMMON.read_text(encoding="utf-8"))
    assert document.flaws == ()
    assert isinstance(document.value, dict)
    return document.value


def _load_smallest_scenario(tmp_path: Path, text: str = _SMALLEST_SCENARIO) -> LoadedScenario:
    (tmp_path / "common").mkdir()
    shutil.copy(_COMMON, tmp_path / "common" / "ja_default.yaml")
    scenario = tmp_path / "mine.yaml"
    scenario.write_text(text, encoding="utf-8")
    return load_scenario(scenario)


def _texts(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _texts(child, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _texts(child, f"{path}[{index}]")
    elif isinstance(value, str):
        yield path, value


def _error_codes() -> frozenset[str]:
    for module in pkgutil.iter_modules(game_world_exception.__path__):
        importlib.import_module(f"{game_world_exception.__name__}.{module.name}")
    codes: set[str] = set()
    pending: list[type[GameWorldDomainException]] = [GameWorldDomainException]
    while pending:
        cls = pending.pop()
        codes.add(cls.error_code)
        pending.extend(cls.__subclasses__())
    return frozenset(codes)


class TestCommonJaDefaultReads:
    """共通の部品 ja_default.yaml が、読み込み処理にそのまま通ることを保証する。"""

    def test_common_part_is_readable_as_yaml(self) -> None:
        """ja_default.yaml は YAML として読め、鍵の重複などの DesignFlaw を持たない。"""
        common = _common()

        assert set(common) == {
            "rules",
            "refusal_texts",
            "built_in_action_perceptions",
            "action_texts",
            "interaction_texts",
            "world_map",
            "choice_descriptions",
            "working_memory_texts",
            "world_words",
            "surroundings_texts",
            "clock",
            "belongings_texts",
            "group_decision_texts",
            "search_texts",
            "name_learning_texts",
            "briefing_headings",
            "monster_health",
            "monster_doing",
            "monster_perceptions",
            "person_perceptions",
            "perception_defaults",
            "defaults",
        }

    def test_smallest_scenario_including_it_loads_without_flaws(self, tmp_path: Path) -> None:
        """場所 1 つと人 1 人だけを書いたシナリオが ja_default.yaml を取り込むと、DesignFlaw を出さずに設計図になり、人は体力 100・荷 20 で始まる。"""
        (haru,) = _load_smallest_scenario(tmp_path).design.initial_world().people

        assert (haru.hp, haru.pack_capacity) == (HitPoints(100, 100), Capacity(20))

    def test_person_attacking_a_beast_deals_ten(self, tmp_path: Path) -> None:
        """ja_default.yaml を取り込んだ世界では、人が獣に打ちかかる痛手 (person_attack_damage) は 10。"""
        rules = _load_smallest_scenario(tmp_path).design.world_rules

        assert rules.person_attack_damage == Damage(10)


def _world_refusal_codes() -> frozenset[str]:
    for module in pkgutil.iter_modules(game_world_exception.__path__):
        importlib.import_module(f"{game_world_exception.__name__}.{module.name}")
    return frozenset(cls.error_code for cls in WorldRefusal.__subclasses__())


class TestRefusalTexts:
    """ja_default.yaml の断りの文の表が、共通の決まりをすべて持ち、集約の断りの鍵が実在する error_code であることを保証する。"""

    def test_common_rule_texts_cover_every_kind(self, tmp_path: Path) -> None:
        """共通の決まりの断りの文は、CommonRuleRefusalKind のすべての種類を持つ。"""
        texts = _load_smallest_scenario(tmp_path).design.refusal_texts

        assert set(texts.common_rules) == set(CommonRuleRefusalKind)

    def test_world_state_texts_name_existing_error_codes(self) -> None:
        """集約の断りの文の鍵は、どれも game_world のドメイン例外の error_code にある (綴り違いの鍵は使われない)。"""
        written = set(_common()["refusal_texts"]["world_state"])  # type: ignore[index]

        assert written - _error_codes() == set()

    def test_every_world_refusal_has_its_text(self) -> None:
        """世界の断りの印 (WorldRefusal) のある例外の error_code は、どれも集約の断りの文の表にある (表に無いと unlisted の文に落ちる)。"""
        written = set(_common()["refusal_texts"]["world_state"])  # type: ignore[index]

        assert _world_refusal_codes() - written == set()

    def test_every_refusal_text_reads_as_something_that_happened(self, tmp_path: Path) -> None:
        """断りの文は、どれも本人が見て分かった過去の出来事の形 (「〜た。」で終わる) で書く。自分の行動のすぐ後の観測として出るため (D2345-2)。"""
        texts = _load_smallest_scenario(tmp_path).design.refusal_texts
        written = (*texts.common_rules.values(), *texts.world_state.values(), texts.hidden, texts.unlisted)

        assert [text.template for text in written if not text.template.endswith("た。")] == []


class TestBuiltInActionPerceptions:
    """ja_default.yaml の組み込みの行為の知覚の文が、世界で行える組み込みの行為をすべて持つことを保証する。"""

    def test_every_built_in_action_has_its_perception(self, tmp_path: Path) -> None:
        """by_kind に、移動・耳を澄ます・待つ・介抱・渡す・拾う・置く・探す・品物を使う・持ち替え・投票・一言の無い名乗り・獣に打ちかかるの知覚の文がある。話すことは声の大きさごとの欄に書くので by_kind に無い。"""
        perceptions = _load_smallest_scenario(tmp_path).design.built_in_action_perceptions

        assert set(perceptions.by_kind) == _BUILT_IN_ACTIONS

    def test_voices_sound_as_loud_as_their_reach(self, tmp_path: Path) -> None:
        """ささやく・ふつうに話す・叫ぶの音の大きさは、それぞれ whisper・normal・very_loud になる。"""
        perceptions = _load_smallest_scenario(tmp_path).design.built_in_action_perceptions

        loudness = [
            sound.loudness
            for sound in (perceptions.whisper.sound, perceptions.ordinary_voice.sound, perceptions.shout.sound)
            if isinstance(sound, SoundDeclaration)
        ]

        assert loudness == [Loudness.WHISPER, Loudness.NORMAL, Loudness.VERY_LOUD]

    def test_shout_is_notable(self, tmp_path: Path) -> None:
        """叫ぶ知覚は目立つ (Notable)。ささやく・ふつうに話すは目立たない (Background)。"""
        perceptions = _load_smallest_scenario(tmp_path).design.built_in_action_perceptions

        assert (perceptions.whisper.salience, perceptions.ordinary_voice.salience, perceptions.shout.salience) == (
            Background(),
            Background(),
            Notable(),
        )

    def test_only_actions_with_a_target_tell_the_target(self, tmp_path: Path) -> None:
        """相手が見る文は、相手のいる渡す・介抱・ささやく・相手に向かって話す・相手に向かって叫ぶにだけあり、ほかの行には無い。"""
        perceptions = _load_smallest_scenario(tmp_path).design.built_in_action_perceptions

        telling = {row.name for row, perception in perceptions.rows() if not isinstance(perception.target, NoTarget)}

        assert telling == {"HAND_OVER", "TEND", "whisper", "speak_to", "shout_to"}

    def test_arriver_knows_only_where_it_arrived(self, tmp_path: Path) -> None:
        """着いた本人には、着いた場所だけを書いた「「{destination}」に着いた。」が届く。"""
        perceptions = _load_smallest_scenario(tmp_path).design.built_in_action_perceptions

        assert perceptions.arrival_known_to_arriver.template == "「{destination}」に着いた。"

    def test_arrival_tells_where_the_actor_came_from(self, tmp_path: Path) -> None:
        """着いた側の見た人の文は、古い run と同じく、来た場所 {origin}・通ってきた通路 {passage}・着いた場所 {destination} の呼び名を書いている。"""
        arrival = _load_smallest_scenario(tmp_path).design.built_in_action_perceptions.arrival

        assert {"origin", "passage", "destination"} <= set(arrival.witness.clear.placeholders())


class TestSurroundingsTexts:
    """ja_default.yaml の場面と知らせの文が、読み込んだ設計図から既定の文として使えることを保証する。"""

    def test_people_here_and_down_here_list_people_with_the_default_joiner(self, tmp_path: Path) -> None:
        """既定の文で 2 人を並べると「ここには{person_1}、{person_2}がいる。」、倒れている人は「{person_1}が倒れている。」の形になる。"""
        texts = _load_smallest_scenario(tmp_path).design.surroundings_texts

        listed = texts.scene_as_seen(people=(Unidentified(), Unidentified()), down=(), dead=()).template
        down = texts.scene_as_seen(people=(), down=(Unidentified(),), dead=()).template

        assert (listed, down) == ("ここには{person_1}、{person_2}がいる。", "{person_1}が倒れている。")

    def test_dead_here_says_the_person_is_not_breathing(self, tmp_path: Path) -> None:
        """既定の文で死んだ人は「{person_1}が倒れたまま、息をしていない。」になり、倒れている人の文と分かれる。"""
        texts = _load_smallest_scenario(tmp_path).design.surroundings_texts

        dead = texts.scene_as_seen(people=(), down=(), dead=(Unidentified(),)).template

        assert dead == "{person_1}が倒れたまま、息をしていない。"

    def test_waking_has_default_text(self, tmp_path: Path) -> None:
        """目覚めの文は「目が覚めた。」が既定になる。"""
        texts = _load_smallest_scenario(tmp_path).design.surroundings_texts

        assert texts.waking.template == "目が覚めた。"


class TestDistantViews:
    """ja_default.yaml を使う場所が、遠景を条件なしで書けて、「遠くに見えるもの:」の節で出せることを保証する。"""

    def test_view_without_when_loads_and_holds(self, tmp_path: Path) -> None:
        """坑道に when と seen_in_dark を書かない遠景を足すと、共通の部品の既定で、いつも満たされる条件 (子の無い all_of) と、暗いと見えない遠景になる。"""
        text = _SMALLEST_SCENARIO.replace(
            "    atmosphere: { lighting: dark }\n",
            "    atmosphere: { lighting: dark }\n    distant_views:\n      - { text: 坑口の向こうに白い空が見える }\n",
        )

        loaded = _load_smallest_scenario(tmp_path, text)
        views = loaded.design.distant_views_of(SpotId("tunnel"))

        assert [view.text.text for view in views.views] == ["坑口の向こうに白い空が見える"]
        assert views.views[0].when == AllOfCondition(children=(), failure_text=NoText())
        assert views.views[0].seen_in_dark is False

    def test_section_heading_and_line_are_the_default_texts(self, tmp_path: Path) -> None:
        """遠景の節の見出しは「遠くに見えるもの:」、1 行は「  - 文」の形が既定になる。"""
        scene = _load_smallest_scenario(tmp_path).design.surroundings_texts.scene

        assert (scene.distant_views, scene.distant_view.format(view="谷")) == ("遠くに見えるもの:", "  - 谷")


class TestBriefingHeadings:
    """ja_default.yaml の、入るときの案内の見出しが、読み込んだ設計図から使えることを保証する。"""

    def test_heading_and_lines_follow_the_old_run(self, tmp_path: Path) -> None:
        """見出しは古い run と同じ「世界の前提」で、題名・概要・地図の見出しの行も古い run の形になる。"""
        headings = _load_smallest_scenario(tmp_path).design.briefing_headings

        assert (headings.premises, headings.title, headings.overview, headings.world_map) == (
            "世界の前提",
            "- 舞台のタイトル: {title}",
            "- 概要: {text}",
            "【この場所の造り】",
        )


class TestMonsterTexts:
    """ja_default.yaml の獣の傷の具合としていることの文が、読み込んだ設計図から使えることを保証する。"""

    def test_health_falls_from_healthy_to_wounded_to_dying_at_seven_and_three_tenths(self, tmp_path: Path) -> None:
        """HP 60 の獣は、42 で「健康」、41 で「傷を負っている」、17 で「瀕死」と描かれる。"""
        health = _load_smallest_scenario(tmp_path).design.monster_health

        assert [health.text_of(HitPoints(hp, 60)).text for hp in (42, 41, 17)] == ["健康", "傷を負っている", "瀕死"]

    def test_resting_beast_is_sleeping(self, tmp_path: Path) -> None:
        """休んでいる獣は「眠っている」と描かれる。"""
        doing = _load_smallest_scenario(tmp_path).design.monster_doing

        assert doing.text_of(Resting()).text == "眠っている"

    def test_health_without_a_tier_from_zero_is_a_design_flaw(self, tmp_path: Path) -> None:
        """傷の具合に 0 から始まる段を書かないシナリオは、monster_health の DesignFlaw で読み込めない。"""
        scenario = _SMALLEST_SCENARIO + "monster_health:\n  - { at_least: 0.5, text: 健康 }\n"

        with pytest.raises(WorldDesignFlawsException) as raised:
            _load_smallest_scenario(tmp_path, scenario)

        assert [flaw.location.field for flaw in raised.value.flaws] == ["monster_health"]


class TestPersonPerceptions:
    """人が倒れたとき・死んだときの文 (person_perceptions) を、書き忘れ・書けない呼び名で読み込みに通さないことを保証する。"""

    def test_common_part_without_it_is_a_design_flaw(self, tmp_path: Path) -> None:
        """共通の部品から person_perceptions を消すと、倒れた文・死んだ文が黙って届かなくならないよう、person_perceptions の DesignFlaw で読み込めない。"""
        common = _COMMON.read_text(encoding="utf-8")
        start = common.index("person_perceptions:\n")
        end = common.index("briefing_headings:\n")
        (tmp_path / "common").mkdir()
        (tmp_path / "common" / "ja_default.yaml").write_text(common[:start] + common[end:], encoding="utf-8")
        scenario = tmp_path / "mine.yaml"
        scenario.write_text(_SMALLEST_SCENARIO, encoding="utf-8")

        with pytest.raises(WorldDesignFlawsException) as raised:
            load_scenario(scenario)

        assert [flaw.location.field for flaw in raised.value.flaws] == ["person_perceptions"]

    def test_common_part_without_the_fell_text_is_a_design_flaw(self, tmp_path: Path) -> None:
        """共通の部品の person_perceptions から倒れた文 (fell) だけを消すと、倒れたことが黙って届かなくならないよう、person_perceptions.fell の DesignFlaw で読み込めない。"""
        common = _COMMON.read_text(encoding="utf-8")
        start = common.index("  fell:\n", common.index("person_perceptions:\n"))
        end = common.index("  died:\n", start)
        (tmp_path / "common").mkdir()
        (tmp_path / "common" / "ja_default.yaml").write_text(common[:start] + common[end:], encoding="utf-8")
        scenario = tmp_path / "mine.yaml"
        scenario.write_text(_SMALLEST_SCENARIO, encoding="utf-8")

        with pytest.raises(WorldDesignFlawsException) as raised:
            load_scenario(scenario)

        assert [flaw.location.field for flaw in raised.value.flaws] == ["person_perceptions.fell"]

    def test_common_part_without_the_died_on_the_spot_text_is_a_design_flaw(self, tmp_path: Path) -> None:
        """共通の部品の person_perceptions からその場で死んだ文 (died_on_the_spot) だけを消すと、刺されてその場で死んだことが黙って届かなくならないよう、person_perceptions.died_on_the_spot の DesignFlaw で読み込めない。"""
        common = _COMMON.read_text(encoding="utf-8")
        start = common.index("  died_on_the_spot:\n", common.index("person_perceptions:\n"))
        end = common.index("  fell_on_the_way:\n", start)
        (tmp_path / "common").mkdir()
        (tmp_path / "common" / "ja_default.yaml").write_text(common[:start] + common[end:], encoding="utf-8")
        scenario = tmp_path / "mine.yaml"
        scenario.write_text(_SMALLEST_SCENARIO, encoding="utf-8")

        with pytest.raises(WorldDesignFlawsException) as raised:
            load_scenario(scenario)

        assert [flaw.location.field for flaw in raised.value.flaws] == ["person_perceptions.died_on_the_spot"]

    @pytest.mark.parametrize("row", ["own_death_after_falling", "own_death_on_the_spot"])
    def test_common_part_without_the_text_for_the_dead_is_a_design_flaw(self, tmp_path: Path, row: str) -> None:
        """共通の部品から、死んだ本人への文のどちらかを消すと、死んだことが本人に黙って届かなくならないよう、その欄の DesignFlaw で読み込めない (#2699)。"""
        lines = _COMMON.read_text(encoding="utf-8").splitlines(keepends=True)
        kept = [line for line in lines if not line.startswith(f"  {row}: ")]
        assert len(lines) - len(kept) == 1
        (tmp_path / "common").mkdir()
        (tmp_path / "common" / "ja_default.yaml").write_text("".join(kept), encoding="utf-8")
        scenario = tmp_path / "mine.yaml"
        scenario.write_text(_SMALLEST_SCENARIO, encoding="utf-8")

        with pytest.raises(WorldDesignFlawsException) as raised:
            load_scenario(scenario)

        assert [flaw.location.field for flaw in raised.value.flaws] == [f"person_perceptions.{row}"]

    def test_died_text_naming_a_target_is_a_design_flaw(self, tmp_path: Path) -> None:
        """シナリオが死んだ文に相手 {target} を書くと、埋める人がいないので person_perceptions の DesignFlaw で読み込めない。"""
        scenario = _SMALLEST_SCENARIO + (
            'person_perceptions:\n  died:\n    witness: { clear: "{target}の前で{actor}が息を引き取った。" }\n'
        )

        with pytest.raises(WorldDesignFlawsException) as raised:
            _load_smallest_scenario(tmp_path, scenario)

        assert [flaw.location.field for flaw in raised.value.flaws] == ["person_perceptions"]


class TestChoiceDescriptions:
    """ja_default.yaml の行動の説明が、新しい世界でできることと食い違わないことを保証する。"""

    def test_travel_to_says_only_the_next_places_can_be_reached(self) -> None:
        """travel_to の説明は、行けるのが場面の見出し (【現在地と周囲】) の「接続先」に並ぶ隣の場所だけだと書き、
        道を探して遠くへ連れて行くようには書かない (#2404)。見出しや接続先の書き方を変えたら、説明も合わせる。"""
        common = _common()
        text = common["choice_descriptions"]["travel_to"]
        scene = common["surroundings_texts"]["scene"]

        assert isinstance(text, str)
        assert f"【{scene['heading']}】の「{scene['destinations'].rstrip(':')}」" in text
        assert "隣の場所" in text
        assert "経路は最短" not in text


class TestPlaceholders:
    """ja_default.yaml の文の中のプレースホルダーが、決まった名前だけであることを保証する。"""

    @pytest.mark.parametrize("section", ["refusal_texts", "perception_defaults", "defaults", "rules"])
    def test_texts_name_only_people(self, section: str) -> None:
        """組み込みの行為の知覚の文のほかは、人のプレースホルダー actor・target・chosen_by_group・each_person しか書かない。
        手が離せない断り (busy) だけは、していることを入れる {doing} も書ける。"""
        also_allowed = {"refusal_texts.common_rules.busy": {"doing"}}
        unknown = {
            path: sorted(person_placeholders_in(text) - _PEOPLE - also_allowed.get(path, set()))
            for path, text in _texts(_common()[section], section)
            if person_placeholders_in(text) - _PEOPLE - also_allowed.get(path, set())
        }

        assert unknown == {}
