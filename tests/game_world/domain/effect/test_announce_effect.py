from __future__ import annotations

from ai_rpg_world.game_world.application.stimulus_translator import StimulusTranslator
from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.person_conditions import IsAtSpotCondition
from ai_rpg_world.game_world.domain.condition.subject import EachPerson
from ai_rpg_world.game_world.domain.condition.text_with_world_values import TextWithWorldValues
from ai_rpg_world.game_world.domain.condition.world_value_reads import PeopleNames, TextWhenEmpty
from ai_rpg_world.game_world.domain.declaration.verb import NoNotice
from ai_rpg_world.game_world.domain.declaration.verb.happening_declaration import HappeningDeclaration
from ai_rpg_world.game_world.domain.design_flaw import DesignLocation
from ai_rpg_world.game_world.domain.effect.announce_effect import AnnounceEffect
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception import AnnouncementStimulus, Notable
from ai_rpg_world.game_world.domain.perception.stimulus_kind_in_delivery_order import StimulusKindInDeliveryOrder
from ai_rpg_world.game_world.domain.value_object import WorldTick
from ai_rpg_world.game_world.domain.value_object.happening_id import HappeningId
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from tests.game_world.domain.condition._builders import vitals
from tests.game_world.domain.effect._builders import ALICE, BOB, CAROL, WORLD, EachPersonIsOneOf
from tests.game_world.support.action_attempt_for_tests import ActionAttemptForTests
from tests.game_world.support.verb_parts_for_tests import AlwaysHolds
from tests.game_world.support.world_design_for_tests import compose_world, flaws_of_composing, nouns, spot
from tests.game_world.support.world_in_memory import world_in_memory

_OFFICE, _SHAFT = spot("office"), spot("shaft")


def _at(where: str) -> PeopleSelection:
    return PeopleSelection(IsAtSpotCondition(who=EachPerson(), spot=spot(where), failure_text=NoText()))


class TestAnnounceEffect:
    """AnnounceEffect が、効果を当てた時点の世界で選んだ人に、その時点の人の名前を並べた知らせを届けることを保証する。"""

    def test_roll_call_names_those_in_the_shaft_to_those_in_the_office(self) -> None:
        """事務所の alice が点呼をし、bob は事務所、carol は坑道にいると、alice と bob に「aliceが点呼をした。carolの姿が無い。」の目立つ知らせが作者の文の順で作られる。そのあと bob が坑道へ移っても、知らせの相手は変わらない。"""
        world = world_in_memory(
            world=WORLD,
            spots=(_OFFICE, _SHAFT),
            people=(ALICE, BOB, CAROL),
            vitals=tuple(map(vitals, (ALICE, BOB, CAROL))),
        )
        for person, place in ((ALICE, _OFFICE), (BOB, _OFFICE), (CAROL, _SHAFT)):
            world.aggregates().whereabouts().place(PersonBody(person), place)
        absent = PeopleNames(
            people=_at("shaft"),
            written_as=TextWithUnassignedPeople("{names}の姿が無い。"),
            when_empty=TextWhenEmpty("全員そろっている。"),
            separator="・",
        )
        roll_call = AnnounceEffect(
            audience=_at("office"),
            text=TextWithWorldValues(TextWithUnassignedPeople("{actor}が点呼をした。{absent}"), {"absent": absent}),
        )

        roll_call.apply(world.facts(), world.aggregates(), ActionAttemptForTests(actor_id=ALICE))
        world.aggregates().whereabouts().teleport(PersonBody(BOB), _SHAFT, WorldTick(0))

        [made] = world.aggregates().scenario_progress().get_events()
        design = compose_world(nouns(spots=(_OFFICE, _SHAFT)))
        assert StimulusTranslator().stimuli_of(made, design, world.facts()) == (
            AnnouncementStimulus(
                audience=frozenset({ALICE, BOB}),
                text=TextWithUnassignedPeople("{actor}が点呼をした。{absent_1}の姿が無い。").about(
                    {"actor": ALICE, "absent_1": CAROL}
                ),
                salience=Notable(),
                kind=StimulusKindInDeliveryOrder.ACT_OR_HAPPENING,
                at=WorldTick(0),
            ),
        )

    def test_naming_the_actor_in_a_happening_is_a_design_flaw(self) -> None:
        """{actor} を書いた知らせを出来事の効果にすると、行った人がいないので、その出来事の効果を場所とする DesignFlaw になる。"""
        bell = AnnounceEffect(
            audience=PeopleSelection(EachPersonIsOneOf(frozenset({ALICE}))),
            text=TextWithWorldValues.plain(TextWithUnassignedPeople("{actor}が鐘を鳴らした。")),
        )
        happening = HappeningDeclaration(
            happening_id=HappeningId("bell"), condition=AlwaysHolds(), effect=bell, once=True, notice=NoNotice()
        )

        flaws = flaws_of_composing(happenings=(happening,))

        assert [flaw.location for flaw in flaws] == [DesignLocation("happening", "bell", "effect")]
