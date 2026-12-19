from __future__ import annotations

from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
from ai_rpg_world.game_world.domain.declaration.progress import AllActionsAllowed, WorldStageDeclaration
from ai_rpg_world.game_world.domain.declaration.progress.no_world_stages import NoWorldStages
from ai_rpg_world.game_world.domain.value_object import WorldId, WorldStageId, WorldTick
from ai_rpg_world.game_world.domain.world_progress import (
    WorldStage,
    WorldStageChange,
    WorldStageChangedEvent,
    WorldStageChangesTookEffectEvent,
)
from tests.game_world.support.memento_for_tests import rebuilt_from_memento

_WORLD = WorldId("village")


def _stage(stage_id: str) -> WorldStageDeclaration:
    return WorldStageDeclaration(
        stage_id=WorldStageId(stage_id),
        allowed_actions=AllActionsAllowed(),
    )


class TestWorldStageAtStart:
    """WorldStage.at_start が、段階を宣言した世界にだけ始まりの段階を作ることを保証する。"""

    def test_declared_initial_stage_starts_one_stage(self) -> None:
        """夜明けを最初の段階とする世界では、tick 0 に夜明けへ入った段階が 1 つできる。"""
        (stage,) = WorldStage.at_start(_WORLD, _stage("dawn"), WorldTick(0))

        assert (stage.current(), stage.entered_at()) == (WorldStageId("dawn"), WorldTick(0))

    def test_no_world_stages_starts_nothing(self) -> None:
        """段階を宣言しない世界 (NoWorldStages) では、段階の集約を作らない。"""
        assert WorldStage.at_start(_WORLD, NoWorldStages(), WorldTick(0)) == ()


class TestWorldStageFromInitialStage:
    """WorldStage.from_initial_stage が、最初の段階に入った状態の段階を作ることを保証する。"""

    def test_starts_in_initial_stage_at_given_tick(self) -> None:
        """昼の議論を最初の段階として tick 0 で作ると、current は昼の議論、entered_at は tick 0。"""
        stage = WorldStage.from_initial_stage(_WORLD, _stage("day_discussion"), WorldTick(0))

        assert stage.current() == WorldStageId("day_discussion")
        assert stage.entered_at() == WorldTick(0)
        assert stage.world_id == _WORLD

    def test_creating_records_no_event(self) -> None:
        """作っただけでは、イベントをためない。"""
        assert WorldStage.from_initial_stage(_WORLD, _stage("day_discussion"), WorldTick(0)).get_events() == []


class TestWorldStageEnter:
    """WorldStage.enter が段階を移り、移ったときだけ出る段階と入る段階を持つイベントをためることを保証する。"""

    def test_enter_moves_to_new_stage_at_given_tick(self) -> None:
        """tick 12 で夜へ enter すると、current は夜、entered_at は tick 12 になる。"""
        stage = WorldStage.from_initial_stage(_WORLD, _stage("day"), WorldTick(0))

        stage.enter(_stage("night"), WorldTick(12))

        assert stage.current() == WorldStageId("night")
        assert stage.entered_at() == WorldTick(12)

    def test_enter_records_event_with_left_and_entered_stage(self) -> None:
        """昼から夜への enter は、世界と、出る昼と入る夜と tick を持つ WorldStageChangedEvent をためる。"""
        stage = WorldStage.from_initial_stage(_WORLD, _stage("day"), WorldTick(0))

        stage.enter(_stage("night"), WorldTick(12))

        [event] = stage.get_events()
        assert isinstance(event, WorldStageChangedEvent)
        assert (event.world_id, event.before, event.after, event.at) == (
            _WORLD,
            WorldStageId("day"),
            WorldStageId("night"),
            WorldTick(12),
        )

    def test_entering_current_stage_changes_nothing(self) -> None:
        """今と同じ昼へ enter しても、entered_at は変わらず、イベントもためない。"""
        stage = WorldStage.from_initial_stage(_WORLD, _stage("day"), WorldTick(0))

        stage.enter(_stage("day"), WorldTick(5))

        assert stage.entered_at() == WorldTick(0)
        assert stage.get_events() == []


class TestWorldStageChangesAwaitingEffect:
    """WorldStage が、入った段階の変化を、効果を当てたと記すまで変わった順に持ち続けることを保証する。"""

    def test_entered_change_awaits_effect(self) -> None:
        """夜明け前から tick 1 に夜明けへ入ると、夜明け前から夜明けへの変化 1 つが効果を待つ。"""
        stage = WorldStage.from_initial_stage(_WORLD, _stage("before_dawn"), WorldTick(0))

        stage.enter(_stage("dawn"), WorldTick(1))

        assert stage.changes_awaiting_effect() == (
            WorldStageChange(before=WorldStageId("before_dawn"), after=WorldStageId("dawn"), at=WorldTick(1)),
        )
        assert stage.has_changes_awaiting_effect() is True

    def test_entering_the_current_stage_adds_no_change(self) -> None:
        """今と同じ段階へ enter しても、効果を待つ変化は増えない。"""
        stage = WorldStage.from_initial_stage(_WORLD, _stage("day"), WorldTick(0))

        stage.enter(_stage("day"), WorldTick(5))

        assert stage.has_changes_awaiting_effect() is False

    def test_noting_changes_took_effect_leaves_changes_entered_meanwhile(self) -> None:
        """夜明けに入った変化を読んだあと昼に入り、読んだ変化だけ効果を当てたと記すと、昼への変化だけが残り、記した変化を持つイベントが 1 つ出る。"""
        stage = WorldStage.from_initial_stage(_WORLD, _stage("before_dawn"), WorldTick(0))
        stage.enter(_stage("dawn"), WorldTick(1))
        read = stage.changes_awaiting_effect()
        stage.enter(_stage("noon"), WorldTick(2))
        stage.clear_events()

        stage.note_changes_took_effect(read)

        assert stage.changes_awaiting_effect() == (
            WorldStageChange(before=WorldStageId("dawn"), after=WorldStageId("noon"), at=WorldTick(2)),
        )
        assert [type(event) for event in stage.get_events()] == [WorldStageChangesTookEffectEvent]
        assert stage.get_events()[0].changes == read

    def test_noting_no_changes_records_no_event(self) -> None:
        """効果を待つ変化が無いときに、何も当てなかったと記しても、イベントは出ない。"""
        stage = WorldStage.from_initial_stage(_WORLD, _stage("day"), WorldTick(0))

        stage.note_changes_took_effect(())

        assert stage.get_events() == []

    def test_changes_awaiting_effect_survive_the_memento(self) -> None:
        """夜明けに入って効果を待つ段階を memento から作り直すと、同じ変化が効果を待っている。"""
        stage = WorldStage.from_initial_stage(_WORLD, _stage("before_dawn"), WorldTick(0))
        stage.enter(_stage("dawn"), WorldTick(1))

        assert WorldStage.from_memento(stage.memento()).changes_awaiting_effect() == stage.changes_awaiting_effect()


def _nouns(*stages: WorldStageDeclaration) -> DeclaredNouns:
    return DeclaredNouns(
        flags=(),
        spots=(),
        passages=(),
        objects=(),
        item_specs=(),
        groupings=(),
        groups=(),
        characters=(),
        world_stages=stages,
        group_decisions=(),
        sections=(),
        outcomes=(),
    )


class TestWorldStageDeclarationIn:
    """WorldStage.declaration_in が、名詞の宣言から今の段階の宣言を引いて返すことを保証する。"""

    def test_answers_declaration_of_current_stage(self) -> None:
        """昼から夜へ移った段階は、昼と夜を宣言した名詞から夜の宣言を返す。"""
        day, night = _stage("day"), _stage("night")
        stage = WorldStage.from_initial_stage(_WORLD, day, WorldTick(0))
        stage.enter(night, WorldTick(12))

        assert stage.declaration_in(_nouns(day, night)) == night


class TestWorldStageMemento:
    """WorldStage を memento から作り直すと、今の段階と入った tick が元と同じになり、イベントは出ないことを保証する。"""

    def test_rebuilt_stage_is_the_same(self) -> None:
        """昼の議論から tick 12 に夜へ移った段階を作り直すと、夜にいて、入ったのは tick 12。"""
        stage = WorldStage.from_initial_stage(_WORLD, _stage("day_discussion"), WorldTick(0))
        stage.enter(_stage("night"), WorldTick(12))

        rebuilt = rebuilt_from_memento(stage)

        assert rebuilt.memento() == stage.memento()
        assert rebuilt.current() == WorldStageId("night")
        assert rebuilt.entered_at() == WorldTick(12)
        assert rebuilt.world_id == _WORLD

    def test_rebuilding_records_no_event(self) -> None:
        """移ったあとの memento から作り直しても、作り直したものはイベントをためていない。"""
        stage = WorldStage.from_initial_stage(_WORLD, _stage("day_discussion"), WorldTick(0))
        stage.enter(_stage("night"), WorldTick(12))

        assert rebuilt_from_memento(stage).get_events() == []
