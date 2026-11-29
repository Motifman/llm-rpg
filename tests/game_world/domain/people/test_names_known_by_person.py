from __future__ import annotations

from ai_rpg_world.game_world.domain.people.names_known_by_person import (
    NamesKnownByPerson,
    PersonNameLearnedEvent,
)
from ai_rpg_world.game_world.domain.value_object import PersonId

_ALICE = PersonId("alice")
_BOB = PersonId("bob")
_CAROL = PersonId("carol")


def _learned(names: NamesKnownByPerson) -> list[tuple[PersonId, PersonId]]:
    return [(event.knower, event.known) for event in names.get_events() if isinstance(event, PersonNameLearnedEvent)]


class TestNamesKnownAtStart:
    """NamesKnownByPerson.start が、初めから名前を知っている人と知らない人を分けることを保証する。"""

    def test_people_given_at_start_are_known_and_others_are_not(self) -> None:
        """bob を知って始まった alice は、bob の名前を知っていて、carol の名前は知らない。"""
        names = NamesKnownByPerson.start(_ALICE, frozenset({_BOB}))

        assert (names.knows(_BOB), names.knows(_CAROL)) == (True, False)

    def test_own_name_is_always_known(self) -> None:
        """誰も知らずに始まった alice も、自分の名前は知っている。"""
        names = NamesKnownByPerson.start(_ALICE, frozenset())

        assert names.knows(_ALICE)


class TestLearningAName:
    """NamesKnownByPerson.learn が、知らなかった名前を知ったときだけ中身を変え、ドメインイベントを出すことを保証する。"""

    def test_learning_an_unknown_name_makes_it_known_and_records_the_event(self) -> None:
        """carol の名前を知らない alice が learn(carol) すると、carol を知り、PersonNameLearnedEvent(alice, carol) が 1 つたまる。"""
        names = NamesKnownByPerson.start(_ALICE, frozenset())

        names.learn(_CAROL)

        assert names.knows(_CAROL)
        assert _learned(names) == [(_ALICE, _CAROL)]

    def test_learning_a_known_name_changes_nothing(self) -> None:
        """すでに bob を知っている alice が learn(bob) しても、中身もイベントも変わらない。"""
        names = NamesKnownByPerson.start(_ALICE, frozenset({_BOB}))
        before = names.memento()

        names.learn(_BOB)

        assert names.memento() == before
        assert _learned(names) == []

    def test_learning_own_name_changes_nothing(self) -> None:
        """alice が learn(alice) しても、自分の名前はもとから知っているので、中身もイベントも変わらない。"""
        names = NamesKnownByPerson.start(_ALICE, frozenset())
        before = names.memento()

        names.learn(_ALICE)

        assert names.memento() == before
        assert _learned(names) == []


class TestNamesKnownMemento:
    """NamesKnownByPerson の memento から作り直すと、知っている名前が保たれることを保証する。"""

    def test_rebuilt_names_keep_what_was_learned(self) -> None:
        """bob を知って始まり carol を知った alice を memento から作り直すと、bob と carol を知っている。"""
        names = NamesKnownByPerson.start(_ALICE, frozenset({_BOB}))
        names.learn(_CAROL)

        rebuilt = NamesKnownByPerson.from_memento(names.memento())

        assert (rebuilt.person, rebuilt.knows(_BOB), rebuilt.knows(_CAROL)) == (_ALICE, True, True)
