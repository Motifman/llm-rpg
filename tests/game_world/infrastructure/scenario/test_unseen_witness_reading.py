"""perceived_as.witness の unseen を、物・持ち物への操作でだけ読み、ほかの欄や組み合わせでは読み込みで止めることを保証する (#2486)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.game_world.domain.declaration.verb import InteractionDeclaration, SeenByNoOne, SightTextsDeclaration
from ai_rpg_world.game_world.domain.design_flaw import DesignFlaw
from ai_rpg_world.game_world.domain.exception.world_design_exception import WorldDesignFlawsException
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.value_object import InteractionId, ItemSpecId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import LoadedScenario, load_scenario
from tests.game_world.support.control_room_scenario import (
    SILENT,
    UNSEEN_WITNESS,
    control_room_text,
    write_control_room,
)

_PERSON_INTERACTION = """person_interactions:
  shove:
    display_label: 突き飛ばす
    precondition: { all_of: [], failure_text: 届かなかった。 }
    success_text: 相手を突き飛ばした。
    effect: no_effect
    perceived_as:
      witness: unseen
      sound: null
"""
_VAULT = """    atmosphere: { lighting: bright }
    sections:
      vault:
        name: 保管庫
        capacity: 2
        reachable_objects: []
        access:
          enter_label: 保管庫に入る
          leave_label: 保管庫から出る
          enter_text: 保管庫に入った。
          leave_text: 保管庫から出た。
          entry_condition: { all_of: [], failure_text: 入れなかった。 }
          perceived_as:
            witness: unseen
            sound: null
  engine_room:
"""


def _load(tmp_path: Path, text: str) -> LoadedScenario:
    return load_scenario(write_control_room(tmp_path, text))


def _flaws(tmp_path: Path, text: str) -> list[DesignFlaw]:
    with pytest.raises(WorldDesignFlawsException) as raised:
        _load(tmp_path, text)
    return list(raised.value.flaws)


def _cut_power_witness(loaded: LoadedScenario) -> SightTextsDeclaration | SeenByNoOne:
    return _cut_power(loaded).perceived_as.witness


def _cut_power_warnings(loaded: LoadedScenario) -> list[str]:
    return [warning.reason for warning in loaded.warnings if "cut_power" in str(warning)]


def _cut_power(loaded: LoadedScenario) -> InteractionDeclaration:
    return loaded.design.interaction_on_item(ItemSpecId("control_terminal"), InteractionId("cut_power"))


class TestReadingUnseen:
    """物・持ち物への操作の witness に unseen と書くと、誰にも見えない操作として読むことを保証する。"""

    def test_unseen_witness_on_item_interaction_reads_as_seen_by_no_one(self, tmp_path: Path) -> None:
        """携帯端末の「配電を落とす」に witness: unseen と書くと、目撃の文ではなく SeenByNoOne として読み、その操作に警告も出さない。"""
        loaded = _load(tmp_path, control_room_text(UNSEEN_WITNESS))

        assert (_cut_power_witness(loaded), _cut_power_warnings(loaded)) == (SeenByNoOne(), [])

    def test_unwritten_witness_is_filled_with_default_text_not_unseen(self, tmp_path: Path) -> None:
        """witness を書かないと、共通の部品の既定の文「{actor}が何かをした。」で埋めて警告し、見えない操作にはしない。"""
        loaded = _load(tmp_path, control_room_text(witness=""))

        witness = _cut_power_witness(loaded)

        assert isinstance(witness, SightTextsDeclaration)
        assert witness.clear == TextWithUnassignedPeople("{actor}が何かをした。")
        assert _cut_power_warnings(loaded) == ["witness is not written; the default text is used"]

    def test_unwritten_witness_without_default_stops_loading(self, tmp_path: Path) -> None:
        """共通の部品に既定の目撃の文が無く、witness も unseen も書かないと、その操作の witness を場所とする DesignFlaw で止まる。"""
        path = write_control_room(tmp_path, control_room_text(witness=""))
        common = tmp_path / "common.yaml"
        common.write_text(
            common.read_text(encoding="utf-8").replace('  witness: { clear: "{actor}が何かをした。" }\n', "", 1),
            encoding="utf-8",
        )

        with pytest.raises(WorldDesignFlawsException) as raised:
            load_scenario(path)

        assert ["perceived_as.witness" in str(flaw) for flaw in raised.value.flaws] == [True]


class TestUnseenWhereItCannotBe:
    """unseen を書けない組み合わせと欄を、読み込みで止めることを保証する。"""

    def test_unseen_with_stealth_stops_loading(self, tmp_path: Path) -> None:
        """witness: unseen と allows_stealth: true を同じ操作に書くと、その操作を場所とし、unseen にできないと言う DesignFlaw で止まる。"""
        text = control_room_text(UNSEEN_WITNESS, SILENT, "        allows_stealth: true\n")

        flaws = _flaws(tmp_path, text)

        assert [("cut_power" in str(flaw), "cannot be unseen" in flaw.reason) for flaw in flaws] == [(True, True)]

    def test_stealth_with_witness_texts_still_loads(self, tmp_path: Path) -> None:
        """allows_stealth: true でも目撃の文を書いた操作は、今どおり読み込める (上の試験の対照)。"""
        text = control_room_text(
            '          witness: { clear: "{actor}が端末を操作した。" }\n', SILENT, "        allows_stealth: true\n"
        )

        assert _cut_power(_load(tmp_path, text)).allows_stealth

    def test_unseen_on_person_interaction_stops_loading(self, tmp_path: Path) -> None:
        """人への操作 shove に witness: unseen と書くと、person_interaction shove の perceived_as を場所とする DesignFlaw で止まる。"""
        text = control_room_text().replace("characters:\n", _PERSON_INTERACTION + "characters:\n")

        flaws = _flaws(tmp_path, text)

        assert [
            (flaw.location.declaration, flaw.location.name, flaw.location.field, "cannot be unseen" in flaw.reason)
            for flaw in flaws
        ] == [("person_interaction", "shove", "perceived_as", True)]

    def test_unseen_on_section_access_stops_loading(self, tmp_path: Path) -> None:
        """区画 vault の出入りの witness に unseen と書くと、その出入り (access) を場所とし、unseen にできないと言う DesignFlaw で止まる。"""
        text = control_room_text().replace("    atmosphere: { lighting: bright }\n  engine_room:\n", _VAULT, 1)

        flaws = _flaws(tmp_path, text)

        assert [("section 'vault' access" in str(flaw), "cannot be unseen" in flaw.reason) for flaw in flaws] == [
            (True, True)
        ]

    def test_unseen_on_built_in_action_stops_loading(self, tmp_path: Path) -> None:
        """組み込みの行為「探る」(search) の witness に unseen と書くと、unseen にできないと言い search を名指す DesignFlaw で止まる。"""
        text = control_room_text() + "built_in_action_perceptions:\n  search:\n    witness: unseen\n    sound: null\n"

        flaws = _flaws(tmp_path, text)

        assert [("cannot be unseen" in flaw.reason and "SEARCH" in flaw.reason) for flaw in flaws] == [True]

    def test_unseen_on_monster_perception_stops_loading(self, tmp_path: Path) -> None:
        """獣が去るときの知覚 (monster_perceptions.left) の witness に unseen と書くと、unseen にできないと言い left を名指す DesignFlaw で止まる。"""
        text = control_room_text() + "monster_perceptions:\n  left:\n    witness: unseen\n    sound: null\n"

        flaws = _flaws(tmp_path, text)

        assert [("cannot be unseen" in flaw.reason and "left" in flaw.reason) for flaw in flaws] == [True]

    def test_unseen_with_failure_witness_stops_loading(self, tmp_path: Path) -> None:
        """witness: unseen と失敗の目撃の文 (on_failure) を同じ操作に書くと、失敗が見えると言う DesignFlaw で止まる。"""
        failure = '          on_failure: { clear: "{actor}が端末を操作したが、何も起きなかった。" }\n'

        flaws = _flaws(tmp_path, control_room_text(UNSEEN_WITNESS, SILENT, failure))

        assert [("cut_power" in str(flaw), "failure is seen" in flaw.reason) for flaw in flaws] == [(True, True)]

    def test_unseen_filled_from_defaults_stops_loading(self, tmp_path: Path) -> None:
        """共通の部品の defaults.perception に witness: unseen と書いても、witness を書かない操作は見えない操作にならず、共通の部品のその欄を場所とする DesignFlaw で止まる。"""
        path = write_control_room(tmp_path, control_room_text(witness=""))
        common = tmp_path / "common.yaml"
        common.write_text(
            common.read_text(encoding="utf-8").replace(
                "  perception: { seen_in_dark: false,", "  perception: { witness: unseen, seen_in_dark: false,", 1
            ),
            encoding="utf-8",
        )

        with pytest.raises(WorldDesignFlawsException) as raised:
            load_scenario(path)

        assert [str(flaw) for flaw in raised.value.flaws] == [
            "common.yaml: world 'world' defaults.perception.witness: "
            "witness: unseen must be written in the declaration itself, not in defaults"
        ]
