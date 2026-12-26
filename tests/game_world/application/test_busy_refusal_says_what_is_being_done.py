"""手が離せない断りが、どのシナリオでも、断られた人がしている途中のことを同じ形で言うことを保証する (#2753)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_rpg_world.being.application.names_for_people import text_naming_people
from ai_rpg_world.being.contract import AgentMove, TextWithPeople
from ai_rpg_world.game_world.application.action.action_reply import ActionRefused
from ai_rpg_world.game_world.application.command_scope import CommandScope
from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.describe_action_taken import (
    DescribeActionTaken,
    DescribeActionTakenCommand,
)
from ai_rpg_world.game_world.application.open_world import OpenWorld, OpenWorldCommand
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import TakeChosenAction, TakeChosenActionCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.action.action_attempt import UsesBody
from ai_rpg_world.game_world.domain.action.common_rule_refusal import Busy as BusyRefusal
from ai_rpg_world.game_world.domain.declaration.verb.action_texts import ActionTextKey
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.person import Busy
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId, SpotId, WorldId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from ai_rpg_world.game_world.infrastructure.world.seedable_random_source import SeedableRandomSource
from ai_rpg_world.game_world.infrastructure.world.sqlite_world_store import SqliteWorldStore

_SCENARIOS = Path(__file__).parents[3] / "data" / "scenarios"
_WORLD = WorldId("world")


def _refused_travel_while_tending(scenario: str, actor: PersonId, fallen: PersonId) -> str:
    design = load_scenario(_SCENARIOS / scenario).design
    store = SqliteWorldStore.create(
        ":memory:", world_id=_WORLD, scenario="s", scenario_hash="s", design=design, random=SeedableRandomSource(0)
    )
    OpenWorld(store)(OpenWorldCommand(world_id=_WORLD, design=design))
    scope = CommandScope(store, CommittedEventsDistributor())
    destination = scope.run(lambda session: _tending(session, design, actor, fallen))

    reply = TakeChosenAction(scope, design, SettleWorldConditions(scope, design))(
        TakeChosenActionCommand(
            actor, AgentMove(call_id="call", tool_name="travel_to", arguments={"destination": destination})
        )
    )

    assert isinstance(reply, ActionRefused) and isinstance(reply.refusal.reason, BusyRefusal)
    noticed = DescribeActionTaken(_WORLD, scope, design, design.day_night)(
        DescribeActionTakenCommand(reply, "call")
    ).noticed
    assert noticed is not None
    body = noticed.body
    return text_naming_people(body) if isinstance(body, TextWithPeople) else body


def _tending(session: WorldSession, design: WorldDesign, actor: PersonId, fallen: PersonId) -> str:
    for character in design.nouns.all_characters():
        name = "名指された人" if character.person_id == fallen else character.person_id.value
        session.people_register().name(character.person_id, DisplayName(name))
    session.aggregates().names_known_by(actor).learn(fallen)
    spot = session.facts().whereabouts().spot_of(PersonBody(actor))
    assert isinstance(spot, SpotId)
    session.aggregates().whereabouts().teleport(PersonBody(fallen), design.nouns.spot_of(spot), WorldTick(0))
    doing = design.action_texts.ongoing_of(ActionTextKey.TEND).about_named({"actor": actor, "target": fallen}, {})
    session.aggregates().vitals(actor).start_action(Busy(until=WorldTick(5), doing=doing, exertion=UsesBody()))
    ends = (passage.far_end_from(spot) for passage in design.nouns.all_passages())
    return next(design.nouns.spot_of(end).name.text for end in ends if end is not None and end != spot)


class TestBusyRefusalInEveryScenario:
    """介抱している途中の人が隣の場所へ行こうとすると、どのシナリオでも、介抱している相手の名前を入れた同じ形の断りが本人に届くことを保証する。"""

    @pytest.mark.parametrize(
        ("scenario", "actor", "fallen"),
        [
            ("mine_village_v2.yaml", "haru", "mio"),
            ("station_drill_v2.yaml", "mori", "sena"),
            ("forbidden_library_v2.yaml", "kaito", "rin"),
            ("survival_island_v5_coop.yaml", "ada", "noah"),
        ],
    )
    def test_refusal_says_whom_the_actor_is_tending(self, scenario: str, actor: str, fallen: str) -> None:
        """断りは「「名指された人」を介抱している最中で、手が離せなかった。」で、していることの中の相手の穴 {target} に名前が入る。"""
        refused = _refused_travel_while_tending(scenario, PersonId(actor), PersonId(fallen))

        assert refused == "「名指された人」を介抱している最中で、手が離せなかった。"
