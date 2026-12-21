from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from ai_rpg_world.being.contract import AgentMove, FrozenJsonObject, PickOne
from ai_rpg_world.game_world.application.action.action_reply import ActionDone, ActionRefused
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.offer_action_choices import OfferActionChoices, OfferActionChoicesCommand
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import (
    TakeChosenAction,
    TakeChosenActionCommand,
    TurnGuidance,
)
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.person.life_state import WorldHappening
from ai_rpg_world.game_world.domain.value_object import Damage, DisplayName, PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore
from tests.game_world.support.unwatched_for_tests import UNWATCHED

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_WORLD = WorldId("world")
_IN_THE_DARK = "暗がりの誰か"
_PUT_IN = "相手の荷に品を入れる"
_ASK_FOR = "サヨから品をもらう"

_INTERACTIONS_GIVING_UP_OWN_AND_NAMED_ITEMS = """
person_interactions:
  put_into_pack:
    display_label: 相手の荷に品を入れる
    arguments: { item: { item: 入れる品の名前 } }
    reaches_unseen: true
    precondition: { all_of: [], failure_text: 入れられなかった。 }
    effect:
      move_item: { from_who: actor, to_who: target, item: { argument: item, place: anywhere } }
    success_text: 相手の荷に品を入れた。
    perceived_as:
      witness: { clear: "{actor}が{target}の荷に品を入れた。" }
      target: { clear: "{actor}があなたの荷に品を入れた。" }
      sound: null
  ask_sayo_for:
    display_label: サヨから品をもらう
    arguments: { item: { item: もらう品の名前 } }
    precondition: { all_of: [], failure_text: もらえなかった。 }
    effect:
      move_item: { from_who: { named: sayo }, to_who: actor, item: { argument: item, place: anywhere } }
    success_text: 品をもらった。
    perceived_as:
      witness: { clear: "{actor}が品をもらった。" }
      target: { clear: "{actor}が品をもらった。" }
      sound: null
"""


@dataclass(frozen=True)
class _Robbery:
    scenario: str
    robber: PersonId
    victim: PersonId
    spot: SpotId
    how: str
    items: dict[str, int]


_CARRIED_IN_THE_VILLAGE = {"カンテラ": 1, "カンテラの油": 3}
_IN_THE_MINE_VILLAGE = _Robbery(
    "mine_village_v2.yaml",
    PersonId("gen"),
    PersonId("sayo"),
    SpotId("company_office"),
    "倒れた相手の持ち物を奪う",
    _CARRIED_IN_THE_VILLAGE,
)
_IN_THE_STATION = _Robbery(
    "station_drill_v2.yaml",
    PersonId("mori"),
    PersonId("kuze"),
    SpotId("medbay"),
    "持ち物を奪う",
    {"解体用カッター": 1, "制御端末": 1},
)


class _TwoPeople:
    """シナリオを開き、行う人と相手の 2 人だけを同じ場所へ移す。"""

    def __init__(self, design: WorldDesign, actor: PersonId, other: PersonId, spot: SpotId) -> None:
        store = SqliteWorldStore.create(
            ":memory:", world_id=_WORLD, scenario="s", scenario_hash="h", design=design, random=SeedableRandomSource(0)
        )
        OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
        self._scope = CommandScope(store, CommittedEventsDistributor())
        self._design = design
        self._actor = actor
        self.other = other
        self._take = TakeChosenAction(self._scope, design, SettleWorldConditions(self._scope, design))

        def move(session: WorldSession) -> None:
            for person in session.facts().people():
                session.people_register().name(person, DisplayName(person.value))
            for person in (actor, other):
                session.aggregates().whereabouts().teleport(
                    PersonBody(person), design.nouns.spot_of(spot), WorldTick(0)
                )

        self._scope.run(move)

    def fell(self, person: PersonId) -> None:
        self._scope.run(
            lambda session: (
                session.aggregates()
                .vitals(person)
                .take_damage(Damage(999), WorldTick(0), WorldHappening(), happened=UNWATCHED)
            )
        )

    def loses_everything(self, person: PersonId) -> None:
        def give_up(session: WorldSession) -> None:
            for item in session.facts().inventory(person).items():
                session.aggregates().inventory(person).give_up(item, WorldTick(0))

        self._scope.run(give_up)

    def items_of(self, person: PersonId) -> list[str]:
        return self._scope.run(
            lambda session: [
                self._design.nouns.item_spec_of(session.facts().item(item).spec_id).name.text
                for item in session.facts().inventory(person).items()
            ]
        )

    def items_offered(self, how: str) -> dict[str, int] | None:
        """``how`` の行が無ければ None。"""
        choices = OfferActionChoices(self._scope, self._design)(OfferActionChoicesCommand(self._actor))
        interact = next(choice for choice in choices.choices if choice.name == "interact")
        for targets in interact.values:
            assert isinstance(targets, PickOne)
            for target in targets.candidates:
                for operations in target.values:
                    assert isinstance(operations, PickOne)
                    for operation in operations.candidates:
                        if operation.label == how:
                            [items] = operation.values
                            assert isinstance(items, PickOne)
                            return {str(item.label): item.count for item in items.candidates}
        return None

    def chooses(self, how: str, item: str, *, target: str | None = None) -> ActionDone | ActionRefused | TurnGuidance:
        handle = self._scope.run(lambda session: session.facts().people_register().handle_of(self.other).value)
        aimed = FrozenJsonObject({"person": handle}) if target is None else target
        move = AgentMove(call_id="call", tool_name="interact", arguments={"target": aimed, "how": how, "item": item})
        return self._take(TakeChosenActionCommand(self._actor, move))


def _told(reply: object) -> str:
    assert isinstance(reply, TurnGuidance) and isinstance(reply.text, str)
    return reply.text


@pytest.fixture(scope="module", params=[_IN_THE_MINE_VILLAGE, _IN_THE_STATION], ids=["mine_village", "station"])
def robbery(request: pytest.FixtureRequest) -> tuple[_Robbery, WorldDesign]:
    declared: _Robbery = request.param
    return declared, load_scenario(_SCENARIOS / declared.scenario).design


class TestItemsTheTargetGivesUp:
    """相手が手放す操作 (持ち物を奪う) で選べる品物が、廃坑の山村と観測所のどちらでも、相手の見えている持ち物になることを保証する。"""

    def _opened(self, robbery: tuple[_Robbery, WorldDesign]) -> tuple[_Robbery, _TwoPeople]:
        declared, design = robbery
        return declared, _TwoPeople(design, declared.robber, declared.victim, declared.spot)

    def test_standing_target_offers_no_robbery(self, robbery: tuple[_Robbery, WorldDesign]) -> None:
        """相手が立っているあいだは、奪う操作が、いまできる操作に並ばない。"""
        declared, people = self._opened(robbery)

        assert people.items_offered(declared.how) is None

    def test_items_of_the_fallen_target_are_offered_and_taken(self, robbery: tuple[_Robbery, WorldDesign]) -> None:
        """倒れた相手の持ち物が数つきで並び、選んだ品が相手から行う人へ移る。"""
        declared, people = self._opened(robbery)
        people.fell(declared.victim)
        first = next(iter(declared.items))
        before = people.items_of(declared.robber)

        assert people.items_offered(declared.how) == declared.items
        assert isinstance(people.chooses(declared.how, first), ActionDone)

        assert sorted(people.items_of(declared.robber)) == sorted([*before, first])
        assert people.items_of(declared.victim).count(first) == declared.items[first] - 1

    def test_item_the_target_does_not_carry_is_refused_with_what_can_be_chosen(
        self, robbery: tuple[_Robbery, WorldDesign]
    ) -> None:
        """倒れた相手が持っていない縄を書くと、選べなかったことと、相手の持ち物を案内する。"""
        declared, people = self._opened(robbery)
        people.fell(declared.victim)

        choosable = "".join(f"「{name}」" for name in declared.items)
        assert (
            _told(people.chooses(declared.how, "縄"))
            == f"「縄」は選べなかった。「奪う品の名前」に選べるのは{choosable}。"
        )

    def test_fallen_target_with_nothing_offers_no_robbery(self, robbery: tuple[_Robbery, WorldDesign]) -> None:
        """倒れた相手が何も持っていなければ、奪う操作は並ばず、書いても選べるのは (なし) と案内する。"""
        declared, people = self._opened(robbery)
        people.fell(declared.victim)
        people.loses_everything(declared.victim)

        assert people.items_offered(declared.how) is None
        assert (
            _told(people.chooses(declared.how, "縄")) == "「縄」は選べなかった。「奪う品の名前」に選べるのは (なし)。"
        )


@pytest.fixture(scope="module")
def village_with_more_interactions(tmp_path_factory: pytest.TempPathFactory) -> WorldDesign:
    folder = tmp_path_factory.mktemp("scenarios")
    (folder / "common").symlink_to(_SCENARIOS / "common")
    village = (_SCENARIOS / "mine_village_v2.yaml").read_text(encoding="utf-8")
    path = folder / "village.yaml"
    path.write_text(
        village.replace("\nperson_interactions:\n", _INTERACTIONS_GIVING_UP_OWN_AND_NAMED_ITEMS, 1), encoding="utf-8"
    )
    return load_scenario(path).design


class TestItemsTheActorGivesUp:
    """行う人が手放す人への操作 (相手の荷に品を入れる) で選べる品物が、相手の様子によらず、行う人の持ち物になることを保証する。"""

    _GEN, _SAYO = PersonId("gen"), PersonId("sayo")

    def _opened(self, design: WorldDesign, spot: str = "company_office") -> _TwoPeople:
        return _TwoPeople(design, self._GEN, self._SAYO, SpotId(spot))

    @pytest.mark.parametrize("fallen", [False, True])
    def test_own_items_are_offered_though_the_target_has_nothing(
        self, village_with_more_interactions: WorldDesign, fallen: bool
    ) -> None:
        """相手が何も持っていなくても、立っていても倒れていても自分の持ち物が並び、選んだ品が相手の荷へ移る。"""
        people = self._opened(village_with_more_interactions)
        people.loses_everything(self._SAYO)
        if fallen:
            people.fell(self._SAYO)

        assert people.items_offered(_PUT_IN) == _CARRIED_IN_THE_VILLAGE
        assert isinstance(people.chooses(_PUT_IN, "カンテラの油"), ActionDone)

        assert people.items_of(self._SAYO) == ["カンテラの油"]

    def test_actor_with_nothing_is_not_offered_the_targets_items(
        self, village_with_more_interactions: WorldDesign
    ) -> None:
        """自分が何も持っていなければ、倒れた相手が品を持っていても操作は並ばず、書いても選べるのは (なし) と案内する。"""
        people = self._opened(village_with_more_interactions)
        people.loses_everything(self._GEN)
        people.fell(self._SAYO)

        assert people.items_offered(_PUT_IN) is None
        assert (
            _told(people.chooses(_PUT_IN, "カンテラ"))
            == "「カンテラ」は選べなかった。「入れる品の名前」に選べるのは (なし)。"
        )

    def test_item_the_actor_does_not_carry_is_refused_with_own_items(
        self, village_with_more_interactions: WorldDesign
    ) -> None:
        """自分が持っていない縄を書くと、自分の持ち物を案内する。"""
        people = self._opened(village_with_more_interactions)

        assert (
            _told(people.chooses(_PUT_IN, "縄"))
            == "「縄」は選べなかった。「入れる品の名前」に選べるのは「カンテラ」「カンテラの油」。"
        )

    def test_own_items_are_offered_toward_someone_unseen(self, village_with_more_interactions: WorldDesign) -> None:
        """暗い縦穴の底で姿の見えない相手へも、自分の持ち物は分かるので並び、選んだ品が相手の荷へ移る。"""
        people = self._opened(village_with_more_interactions, "lift_landing")

        assert people.items_offered(_PUT_IN) == _CARRIED_IN_THE_VILLAGE
        assert isinstance(people.chooses(_PUT_IN, "カンテラの油", target=_IN_THE_DARK), ActionDone)

        assert people.items_of(self._SAYO).count("カンテラの油") == 4


class TestItemsANamedPersonGivesUp:
    """シナリオが名前で指した人が手放す操作で選べる品物が、その人の見えている持ち物になることを保証する。"""

    def test_items_seen_on_the_named_person_are_offered(self, village_with_more_interactions: WorldDesign) -> None:
        """何も持たないハルにも、倒れて持ち物の見えるサヨのカンテラと油が並ぶ。"""
        people = _TwoPeople(
            village_with_more_interactions, PersonId("haru"), PersonId("sayo"), SpotId("company_office")
        )
        people.loses_everything(PersonId("haru"))
        people.fell(PersonId("sayo"))

        assert people.items_offered(_ASK_FOR) == _CARRIED_IN_THE_VILLAGE
