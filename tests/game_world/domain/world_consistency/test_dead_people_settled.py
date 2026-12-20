from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.action.acting_person import NoActingPerson
from ai_rpg_world.game_world.domain.exception.world_consistency_exception import WorldInconsistentException
from ai_rpg_world.game_world.domain.person import PersonOutcomes, PersonVitals, WorldHappening
from ai_rpg_world.game_world.domain.person.person_outcomes import Died
from ai_rpg_world.game_world.domain.rules.death_rule import DeathRule
from ai_rpg_world.game_world.domain.value_object import Damage, HitPoints, PersonId, Ticks, WorldTick
from ai_rpg_world.game_world.domain.whereabouts import DepartedPerson, PersonBody, Whereabouts
from ai_rpg_world.game_world.domain.world_consistency import DeadPeopleSettled
from ai_rpg_world.game_world.domain.world_progress import GroupDecision, VoteFor
from tests.game_world.application.world_for_handler_tests import WORLD, WiredWorld, rules
from tests.game_world.support.verb_declarations_for_tests import ANONYMOUS_START, everyone_votes_on
from tests.game_world.support.world_design_for_tests import character, compose_world, group_decision, nouns, spot

AKI = PersonId("aki")
HARU = PersonId("haru")
NATSU = PersonId("natsu")
EVERYONE = (AKI, HARU, NATSU)
SQUARE = spot("square")
EXILE = group_decision("exile")
NOW = WorldTick(0)
FULL_HP = HitPoints(current=10, maximum=10)


def _vitals(person: PersonId, *, dead: bool) -> PersonVitals:
    vitals = PersonVitals.start(person, FULL_HP)
    if dead:
        vitals.take_damage(Damage(FULL_HP.current), NOW, WorldHappening())
        vitals.pass_time(NOW, DeathRule(grace=Ticks(0)), rules().hunger, rules().fatigue, travelled=False)
    return vitals


def _check(
    *,
    natsu_dead: bool = True,
    natsu_outcome_decided: bool = True,
    natsu_placed_as_departed: bool = True,
    departed_persons_act: bool = True,
    exile_voters: tuple[PersonId, ...] = (AKI, HARU),
    exile_choices: tuple[PersonId, ...] = (AKI, HARU),
    exile_closed: bool = False,
) -> None:
    design = compose_world(
        nouns(
            spots=[SQUARE],
            characters=[character(person.value, "square") for person in EVERYONE],
            group_decisions=[EXILE],
        ),
        group_decision_rules=[everyone_votes_on(EXILE)],
        world_rules=rules(departed_persons_act=departed_persons_act),
    )
    whereabouts = Whereabouts.start(WORLD)
    for person in EVERYONE:
        whereabouts.place(PersonBody(person), SQUARE)
    if natsu_placed_as_departed:
        whereabouts.place(DepartedPerson(NATSU), SQUARE)
    outcomes = PersonOutcomes.start(WORLD, EVERYONE)
    if natsu_outcome_decided:
        outcomes.decide(NATSU, Died(), NOW)
    exile = GroupDecision.not_started(EXILE)
    exile.start(frozenset(exile_voters), frozenset(exile_choices), NoActingPerson(), frozenset(), ANONYMOUS_START)
    if exile_closed:
        exile.close()
    world = WiredWorld(
        design,
        whereabouts,
        outcomes,
        exile,
        _vitals(AKI, dead=False),
        _vitals(HARU, dead=False),
        _vitals(NATSU, dead=natsu_dead),
    )
    world.read(lambda session: DeadPeopleSettled.require(session.facts()))


class TestDeadPeopleSettled:
    """DeadPeopleSettled.require が、死んだ人の結末・去った人としての居場所・開いている投票の 3 つが死に追いついていない世界で、食い違いを並べて止めることを保証する。"""

    def test_settled_death_passes(self) -> None:
        """死んだナツの結末が決まり、去ったナツが広場に置かれ、開いている追放の投票にナツがいなければ、何も投げない。"""
        _check()

    def test_dead_person_without_outcome_is_inconsistent(self) -> None:
        """死んだナツの結末が決まっていないと、WorldInconsistentException に「natsu is dead but has no outcome」が出る。"""
        with pytest.raises(WorldInconsistentException, match="natsu is dead but has no outcome"):
            _check(natsu_outcome_decided=False)

    def test_dead_person_not_placed_as_departed_is_inconsistent_where_departed_people_act(self) -> None:
        """去った人の動く世界で、死んだナツが去った人として置かれていないと、WorldInconsistentException に「natsu is dead but is not placed as a departed person」が出る。"""
        with pytest.raises(WorldInconsistentException, match="natsu is dead but is not placed as a departed person"):
            _check(natsu_placed_as_departed=False)

    def test_dead_person_not_placed_as_departed_passes_where_departed_people_do_not_act(self) -> None:
        """去った人の動かない世界では、死んだナツが去った人として置かれていなくても、何も投げない。"""
        _check(departed_persons_act=False, natsu_placed_as_departed=False)

    def test_dead_voter_in_open_decision_is_inconsistent(self) -> None:
        """開いている追放の投票で、死んだナツが投票する人に残っていると、WorldInconsistentException に「natsu is dead but is still in the open exile」が出る。"""
        with pytest.raises(WorldInconsistentException, match="natsu is dead but is still in the open exile"):
            _check(exile_voters=EVERYONE)

    def test_dead_choice_in_open_decision_is_inconsistent(self) -> None:
        """開いている追放の投票で、死んだナツが選ばれる人に残っていると、WorldInconsistentException に「natsu is dead but is still in the open exile」が出る。"""
        with pytest.raises(WorldInconsistentException, match="natsu is dead but is still in the open exile"):
            _check(exile_choices=EVERYONE)

    def test_dead_person_in_closed_decision_passes(self) -> None:
        """締まった追放の投票なら、死んだナツが投票する人と選ばれる人に残っていても、何も投げない。"""
        _check(exile_voters=EVERYONE, exile_choices=EVERYONE, exile_closed=True)

    def test_living_person_is_not_held_to_the_rules_of_the_dead(self) -> None:
        """ナツが生きていれば、結末が決まらず、去った人として置かれず、開いている投票にいても、何も投げない。"""
        _check(
            natsu_dead=False,
            natsu_outcome_decided=False,
            natsu_placed_as_departed=False,
            exile_voters=EVERYONE,
            exile_choices=EVERYONE,
        )

    def test_every_gap_of_the_dead_is_listed_at_once(self) -> None:
        """死んだナツの 3 つが全部追いついていないと、1 つの WorldInconsistentException に 3 つとも並ぶ。"""
        with pytest.raises(WorldInconsistentException) as raised:
            _check(natsu_outcome_decided=False, natsu_placed_as_departed=False, exile_voters=EVERYONE)

        assert str(raised.value).count("natsu is dead but") == 3
