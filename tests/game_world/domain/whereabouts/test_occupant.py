from __future__ import annotations

from ai_rpg_world.game_world.domain.value_object import MonsterId, PersonId
from ai_rpg_world.game_world.domain.whereabouts import DepartedPerson, MonsterBody, PersonBody


class TestPeopleHoldingItems:
    """居る者のうち、人の体だけが品物を手に持つ人として数えられることを保証する。"""

    def test_person_body_holds_items_as_the_person(self) -> None:
        """人の体 (PersonBody) は、その人が品物を手に持つ。"""
        assert PersonBody(PersonId("alice")).people_holding_items() == (PersonId("alice"),)

    def test_departed_person_holds_nothing(self) -> None:
        """去った人 (DepartedPerson) には手が無く、品物を持つ人はいない。"""
        assert DepartedPerson(PersonId("alice")).people_holding_items() == ()

    def test_monster_body_holds_nothing(self) -> None:
        """獣の体 (MonsterBody) は品物を持たない。"""
        assert MonsterBody(MonsterId("north_beast_1")).people_holding_items() == ()


class TestPeopleShownSurroundingsOnArrival:
    """居る者が着いたとき、着いた場所の周りを誰に見せるかを、居る者の種類ごとに保証する。"""

    def test_person_body_shows_the_person(self) -> None:
        """人の体 (PersonBody) が着くと、その人に周りを見せる。"""
        assert PersonBody(PersonId("alice")).people_shown_surroundings_on_arrival() == (PersonId("alice"),)

    def test_departed_person_shows_the_person(self) -> None:
        """去った人 (DepartedPerson) が着いても、その人に周りを見せる。"""
        assert DepartedPerson(PersonId("alice")).people_shown_surroundings_on_arrival() == (PersonId("alice"),)

    def test_monster_body_shows_no_one(self) -> None:
        """獣の体 (MonsterBody) が着いても、周りを見せる人はいない。"""
        assert MonsterBody(MonsterId("north_beast_1")).people_shown_surroundings_on_arrival() == ()


class TestPeopleSeenByMonsters:
    """居る者のうち、人の体だけが獣に見られる人として数えられることを保証する。"""

    def test_person_body_is_seen_as_the_person(self) -> None:
        """人の体 (PersonBody) は、その人として獣に見られる。"""
        assert PersonBody(PersonId("alice")).people_seen_by_monsters() == (PersonId("alice"),)

    def test_departed_person_and_monster_body_are_not_seen(self) -> None:
        """去った人 (DepartedPerson) と獣の体 (MonsterBody) は、獣に見られる人にならない。"""
        assert (
            DepartedPerson(PersonId("alice")).people_seen_by_monsters(),
            MonsterBody(MonsterId("north_beast_1")).people_seen_by_monsters(),
        ) == ((), ())
