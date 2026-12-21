"""準備した人がいるとき、人数がそろったときだけ成り立つ前提条件の判定を保証する。"""

from __future__ import annotations

from ai_rpg_world.domain.world_graph.entity.spot_object import SpotObject
from ai_rpg_world.domain.world_graph.enum.interaction_condition_type import InteractionConditionTypeEnum
from ai_rpg_world.domain.world_graph.enum.interaction_effect_type import InteractionEffectTypeEnum
from ai_rpg_world.domain.world_graph.enum.spot_object_type import SpotObjectTypeEnum
from ai_rpg_world.domain.world_graph.service.spot_interaction_service import SpotInteractionService
from ai_rpg_world.domain.world_graph.value_object.interaction_condition import InteractionCondition
from ai_rpg_world.domain.world_graph.value_object.interaction_def import InteractionDef
from ai_rpg_world.domain.world_graph.value_object.interaction_effect import InteractionEffect
from ai_rpg_world.domain.world_graph.value_object.spot_object_id import SpotObjectId


class TestPreparedActionConditionEvaluation:
    """PREPARED_ACTION 条件と SpotInteractionService の統合テスト"""

    def _cooperative_door(self) -> SpotObject:
        """PREPARED_ACTION 条件付きのドアオブジェクト"""
        return SpotObject(
            object_id=SpotObjectId.create(1),
            name="Heavy Door",
            description="重い扉。一人では開けられない。",
            object_type=SpotObjectTypeEnum.DOOR,
            state={"open": False},
            interactions=(
                InteractionDef(
                    action_name="open",
                    display_label="開ける",
                    preconditions=(
                        InteractionCondition(
                            condition_type=InteractionConditionTypeEnum.PREPARED_ACTION,
                            prepared_action_id="hold_door",
                            failure_message="誰かがドアを支えていないと開けられない。",
                        ),
                    ),
                    effects=(
                        InteractionEffect(
                            effect_type=InteractionEffectTypeEnum.CHANGE_OBJECT_STATE,
                            parameters={"state_updates": {"open": True}},
                        ),
                        InteractionEffect(
                            effect_type=InteractionEffectTypeEnum.SHOW_MESSAGE,
                            parameters={"message": "協力してドアを開けた！"},
                        ),
                    ),
                ),
            ),
        )

    def test_interaction_fails_without_preparation(self) -> None:
        """準備なしでは協力アクションが失敗すること"""
        svc = SpotInteractionService()
        door = self._cooperative_door()
        idef = svc.find_interaction(door, "open")
        assert idef is not None
        ok, msg = svc.can_interact(idef, door, frozenset(), frozenset())
        assert ok is False
        assert "支えていない" in (msg or "")

    def test_interaction_succeeds_with_preparation(self) -> None:
        """他プレイヤーが準備済みなら協力アクションが成功すること"""
        svc = SpotInteractionService()
        door = self._cooperative_door()
        idef = svc.find_interaction(door, "open")
        assert idef is not None
        flags = frozenset({"prepared:hold_door:1"})
        ok, msg = svc.can_interact(idef, door, frozenset(), flags)
        assert ok is True


class TestPlayersAtSpotCondition:
    """PLAYERS_AT_SPOT 条件のテスト"""

    def _multi_player_switch(self) -> SpotObject:
        return SpotObject(
            object_id=SpotObjectId.create(2),
            name="Heavy Switch",
            description="2人で押す必要がある。",
            object_type=SpotObjectTypeEnum.SWITCH,
            state={},
            interactions=(
                InteractionDef(
                    action_name="push",
                    display_label="押す",
                    preconditions=(
                        InteractionCondition(
                            condition_type=InteractionConditionTypeEnum.PLAYERS_AT_SPOT,
                            required_player_count=2,
                            failure_message="2人以上で押す必要がある。",
                        ),
                    ),
                    effects=(
                        InteractionEffect(
                            effect_type=InteractionEffectTypeEnum.SET_FLAG,
                            parameters={"flag_name": "switch_pressed"},
                        ),
                    ),
                ),
            ),
        )

    def test_fails_with_one_player(self) -> None:
        """1人では PLAYERS_AT_SPOT=2 の条件を満たさないこと"""
        svc = SpotInteractionService()
        sw = self._multi_player_switch()
        idef = svc.find_interaction(sw, "push")
        assert idef is not None
        ok, msg = svc.can_interact(idef, sw, frozenset(), frozenset(), spot_presence_count=1)
        assert ok is False
        assert "2人" in (msg or "")

    def test_succeeds_with_two_players(self) -> None:
        """2人いれば PLAYERS_AT_SPOT=2 の条件を満たすこと"""
        svc = SpotInteractionService()
        sw = self._multi_player_switch()
        idef = svc.find_interaction(sw, "push")
        assert idef is not None
        ok, msg = svc.can_interact(idef, sw, frozenset(), frozenset(), spot_presence_count=2)
        assert ok is True
