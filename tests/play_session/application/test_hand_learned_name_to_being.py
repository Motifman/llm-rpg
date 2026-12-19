from __future__ import annotations

from ai_rpg_world.being.contract import AgentMove
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.game_world.application.settle_world_conditions import SettleWorldConditions
from ai_rpg_world.game_world.application.take_chosen_action import TakeChosenAction, TakeChosenActionCommand
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.value_object import PersonId, SpotId, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from tests.play_session.mine_village_session import ENVIRONMENT_NAME, MineVillageSession, mine_village_design


def _names_on_harus_roster(session: MineVillageSession) -> list[tuple[str, str, bool]]:
    return [
        (acquaintance.environment_name, acquaintance.name, acquaintance.knows_name)
        for acquaintance in session.acquaintances.get(BeingId("haru")).acquaintances
    ]


class TestHandLearnedNameToBeing:
    """世界で人が名前を知ったことが、その人を動かす Being の知り合いの名簿に残ることを保証する (#2384)。"""

    def test_haru_learning_gens_name_in_the_world_puts_gen_on_harus_roster(self) -> None:
        """世界でハルがゲンの名前を知って確定すると、ハルを動かす Being の名簿に、廃坑の山村のゲンが名前つきで載る。"""
        session = MineVillageSession(delivers_world_events=True).started()

        session.scope.run(lambda world: world.aggregates().names_known_by(PersonId("haru")).learn(PersonId("gen")))

        assert (ENVIRONMENT_NAME, "ゲン", True) in _names_on_harus_roster(session)

    def test_name_told_twice_puts_gen_on_the_roster_once(self) -> None:
        """「ハルがゲンの名前を知った」を 2 度受けても、ハルの名簿のゲンは 1 人のまま。"""
        session = MineVillageSession().started()

        session.hand_learned_name.learned_name(PersonId("haru"), PersonId("gen"))
        session.hand_learned_name.learned_name(PersonId("haru"), PersonId("gen"))

        assert [name for _, name, _ in _names_on_harus_roster(session)].count("ゲン") == 1

    def test_gen_saying_his_own_name_puts_gen_on_harus_roster(self) -> None:
        """明るい事務所でゲンが「わしはゲンだ」と話すと、聞いたハルを動かす Being の名簿に、ゲンが名前つきで載る (#2437)。"""
        session = MineVillageSession(delivers_world_events=True).started()
        session.scope.run(_gen_and_haru_in_the_office)

        TakeChosenAction(
            session.scope, mine_village_design(), SettleWorldConditions(session.scope, mine_village_design())
        )(
            TakeChosenActionCommand(
                PersonId("gen"),
                AgentMove(
                    call_id="call",
                    tool_name="speak",
                    arguments={"reach": "ふつうの声で話す", "content": "わしはゲンだ"},
                ),
            )
        )

        assert (ENVIRONMENT_NAME, "ゲン", True) in _names_on_harus_roster(session)


def _gen_and_haru_in_the_office(world: WorldSession) -> None:
    office = mine_village_design().nouns.spot_of(SpotId("company_office"))
    for person in (PersonId("gen"), PersonId("haru")):
        world.aggregates().whereabouts().teleport(PersonBody(person), office, WorldTick(0))
