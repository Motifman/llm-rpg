"""物・持ち物・人への操作と区画の出入りの perceived_as に書いた知らせ (announcement) は誰にも届かないので、読み込みで止めることを保証する (#2495)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.game_world.domain.declaration.no_announcement import NoAnnouncement
from ai_rpg_world.game_world.domain.exception.world_design_exception import WorldDesignFlawsException
from ai_rpg_world.game_world.domain.value_object import InteractionId, ItemSpecId
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from tests.game_world.support.control_room_scenario import SILENT, control_room_text, write_control_room

_ANNOUNCEMENT = "announcement: { audience: { where: { all_of: [] } }, text: 端末が短く鳴った。 }\n"
_WITNESS = '          witness: { clear: "{actor}が端末を操作した。" }\n'


def _perceived_as(indent: str, announcement: str) -> str:
    return (
        f"{indent}perceived_as:\n"
        f'{indent}  witness: {{ clear: "{{actor}}が何かをした。" }}\n'
        f"{indent}  sound: null\n"
        f"{indent}  {announcement}"
    )


def _with_object(announcement: str) -> str:
    console = (
        "    atmosphere: { lighting: bright }\n"
        "    objects:\n"
        "      console:\n"
        "        name: 制御盤\n"
        "        description: 壁に据えられた制御盤。\n"
        "        interactions:\n"
        "          reset_console:\n"
        "            display_label: 制御盤を戻す\n"
        "            precondition: { all_of: [], failure_text: 制御盤が反応しなかった。 }\n"
        "            success_text: 制御盤を戻した。\n"
        "            effect: no_effect\n" + _perceived_as("            ", announcement) + "  engine_room:\n"
    )
    return control_room_text(_WITNESS, SILENT).replace(
        "    atmosphere: { lighting: bright }\n  engine_room:\n", console, 1
    )


def _with_person_interaction(announcement: str) -> str:
    shove = (
        "person_interactions:\n"
        "  shove:\n"
        "    display_label: 突き飛ばす\n"
        "    precondition: { all_of: [], failure_text: 届かなかった。 }\n"
        "    success_text: 相手を突き飛ばした。\n"
        "    effect: no_effect\n" + _perceived_as("    ", announcement)
    )
    return control_room_text(_WITNESS, SILENT).replace("characters:\n", shove + "characters:\n", 1)


def _with_section(announcement: str) -> str:
    vault = (
        "    atmosphere: { lighting: bright }\n"
        "    sections:\n"
        "      vault:\n"
        "        name: 保管庫\n"
        "        capacity: 2\n"
        "        reachable_objects: []\n"
        "        access:\n"
        "          enter_label: 保管庫に入る\n"
        "          leave_label: 保管庫から出る\n"
        "          enter_text: 保管庫に入った。\n"
        "          leave_text: 保管庫から出た。\n"
        "          entry_condition: { all_of: [], failure_text: 入れなかった。 }\n"
        + _perceived_as("          ", announcement)
        + "  engine_room:\n"
    )
    return control_room_text(_WITNESS, SILENT).replace(
        "    atmosphere: { lighting: bright }\n  engine_room:\n", vault, 1
    )


def _flaw_reasons(tmp_path: Path, text: str) -> list[str]:
    with pytest.raises(WorldDesignFlawsException) as raised:
        load_scenario(write_control_room(tmp_path, text))
    return [str(flaw) for flaw in raised.value.flaws]


class TestAnnouncementInOperationStopsLoading:
    """操作と区画の出入りの perceived_as に知らせを書くと、その宣言を場所とし、知らせが届かないと言う DesignFlaw で止まることを保証する。"""

    def test_announcement_on_item_interaction_stops_loading(self, tmp_path: Path) -> None:
        """持ち物 (携帯端末) の操作 cut_power の perceived_as に announcement を書くと、cut_power を場所とし announce できないと言う DesignFlaw 1 件で止まる。"""
        text = control_room_text(_WITNESS, SILENT, "          " + _ANNOUNCEMENT)

        reasons = _flaw_reasons(tmp_path, text)

        assert [("cut_power" in reason, "cannot announce" in reason) for reason in reasons] == [(True, True)]

    def test_announcement_on_object_interaction_stops_loading(self, tmp_path: Path) -> None:
        """場所の物 (制御盤) の操作 reset_console の perceived_as に announcement を書くと、reset_console を場所とし announce できないと言う DesignFlaw 1 件で止まる。"""
        reasons = _flaw_reasons(tmp_path, _with_object(_ANNOUNCEMENT))

        assert [("reset_console" in reason, "cannot announce" in reason) for reason in reasons] == [(True, True)]

    def test_announcement_on_person_interaction_stops_loading(self, tmp_path: Path) -> None:
        """人への操作 shove の perceived_as に announcement を書くと、shove を場所とし announce できないと言う DesignFlaw 1 件で止まる。"""
        reasons = _flaw_reasons(tmp_path, _with_person_interaction(_ANNOUNCEMENT))

        assert [("shove" in reason, "cannot announce" in reason) for reason in reasons] == [(True, True)]

    def test_announcement_on_section_access_stops_loading(self, tmp_path: Path) -> None:
        """区画 vault の出入りの perceived_as に announcement を書くと、その出入り (access) を場所とし announce できないと言う DesignFlaw 1 件で止まる。"""
        reasons = _flaw_reasons(tmp_path, _with_section(_ANNOUNCEMENT))

        assert [("section 'vault' access" in reason, "cannot announce" in reason) for reason in reasons] == [
            (True, True)
        ]


class TestNullAnnouncementStillLoads:
    """announcement: null と書いた、または書かなかった操作と区画の出入りは、今どおり読み込めることを保証する (上の試験の対照)。"""

    def test_null_announcement_on_item_interaction_loads(self, tmp_path: Path) -> None:
        """cut_power の perceived_as に announcement: null と明示すると読み込め、知らせは NoAnnouncement になる。"""
        text = control_room_text(_WITNESS, SILENT, "          announcement: null\n")

        loaded = load_scenario(write_control_room(tmp_path, text))

        cut_power = loaded.design.interaction_on_item(ItemSpecId("control_terminal"), InteractionId("cut_power"))
        assert cut_power.perceived_as.announcement == NoAnnouncement()

    @pytest.mark.parametrize("build", [_with_object, _with_person_interaction, _with_section])
    def test_null_announcement_on_object_person_and_section_loads(self, tmp_path: Path, build) -> None:
        """物・人への操作と区画の出入りに announcement: null と書いたシナリオは、DesignFlaw を出さずに読み込める。"""
        load_scenario(write_control_room(tmp_path, build("announcement: null\n")))
