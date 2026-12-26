from __future__ import annotations

import pytest

from ai_rpg_world.being.domain.being_exceptions import VisitedPlacesValidationException
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.visited_places import VisitedPlace, VisitedPlaces, WalkedPath

GEN = BeingId("being_gen")


class TestVisitedPlaces:
    """VisitedPlaces が、Being が訪れた場所を、環境の名前ごとに覚えることを保証する。"""

    def test_place_not_visited_yet_is_unknown(self) -> None:
        """まだ訪れていない場所は、訪れたことにならない。"""
        assert not VisitedPlaces.empty(GEN).has_visited(environment_name="廃坑の山村", place="南の坑道")

    def test_visited_place_is_remembered(self) -> None:
        """訪れた場所は、同じ環境の名前で問えば、訪れたことになる。"""
        places = VisitedPlaces.empty(GEN)

        places.visit(environment_name="廃坑の山村", place="南の坑道", ways_out=())

        assert places.has_visited(environment_name="廃坑の山村", place="南の坑道")

    def test_same_place_name_in_another_environment_is_not_visited(self) -> None:
        """別の環境の同じ名前の場所は、訪れたことにならない。"""
        places = VisitedPlaces.empty(GEN)

        places.visit(environment_name="廃坑の山村", place="井戸", ways_out=())

        assert not places.has_visited(environment_name="遭難の島", place="井戸")

    def test_visiting_twice_keeps_one_record(self) -> None:
        """同じ場所を 2 回訪れても、記録は 1 件のまま。"""
        places = VisitedPlaces.empty(GEN)

        places.visit(environment_name="廃坑の山村", place="井戸", ways_out=())
        places.visit(environment_name="廃坑の山村", place="井戸", ways_out=())

        assert places.places == (VisitedPlace(environment_name="廃坑の山村", place="井戸"),)

    @pytest.mark.parametrize(("environment_name", "place"), [(" ", "井戸"), ("廃坑の山村", "")])
    def test_blank_name_is_rejected(self, environment_name: str, place: str) -> None:
        """環境の名前か場所の名前が空なら VisitedPlacesValidationException を投げ、何も覚えない。"""
        places = VisitedPlaces.empty(GEN)

        with pytest.raises(VisitedPlacesValidationException):
            places.visit(environment_name=environment_name, place=place, ways_out=())
        assert places.places == ()


class TestVisitedPlacesMemento:
    """VisitedPlaces の memento が、訪れた順をそのまま作り直せることを保証する (#2346)。"""

    def test_memento_round_trips_in_the_order_visited(self) -> None:
        """南の坑道、事務所の順に訪れた記録を memento から作り直すと、memento が元と同じで、並びも変わらない。"""
        places = VisitedPlaces.empty(GEN)
        places.visit(environment_name="廃坑の山村", place="南の坑道", ways_out=())
        places.visit(environment_name="廃坑の山村", place="事務所", ways_out=())

        restored = VisitedPlaces.from_memento(places.memento())

        assert restored.memento() == places.memento()
        assert restored.being_id == GEN
        assert [p.place for p in restored.places] == ["南の坑道", "事務所"]


ENV = "丘の村"


def _walk(places: VisitedPlaces, *steps: tuple[str, tuple[str, ...]], environment_name: str = ENV) -> None:
    for place, ways_out in steps:
        places.visit(environment_name=environment_name, place=place, ways_out=ways_out)


def _routes(places: VisitedPlaces, place: str, ways_out: tuple[str, ...] = ()) -> tuple[tuple[str, ...], ...]:
    return places.walked_routes_from(environment_name=ENV, place=place, ways_out=ways_out)


class TestWalkedRoutes:
    """VisitedPlaces.walked_routes_from が、歩いた道だけをたどって、今の場所から行き止まりまでの道のりを返すことを保証する (#2752)。"""

    def test_no_route_before_walking_anywhere(self) -> None:
        """どこも歩いていなければ、道のりは 1 つも無い。"""
        places = VisitedPlaces.empty(GEN)
        _walk(places, ("門", ("広場",)))

        assert _routes(places, "門", ("広場",)) == ()

    def test_route_just_walked_is_shown_before_it_is_recorded(self) -> None:
        """門から広場に着いたばかりで、広場をまだ記録していなくても、広場の接続先に門があれば「広場 - 門」が出る。"""
        places = VisitedPlaces.empty(GEN)
        _walk(places, ("門", ("広場",)))

        assert _routes(places, "広場", ("門", "塔")) == (("広場", "門"),)

    def test_place_reached_without_a_way_from_the_last_place_is_not_joined(self) -> None:
        """広場の接続先に、前にいた門が無ければ (呼び集められて移されたときなど)、門と広場はつながない。"""
        places = VisitedPlaces.empty(GEN)
        _walk(places, ("門", ("畑",)), ("広場", ("塔",)))

        assert places.memento().paths == ()
        assert _routes(places, "広場", ("塔",)) == ()

    def test_staying_in_the_same_place_joins_nothing(self) -> None:
        """同じ場所で 2 手続けても、つながりは増えない。"""
        places = VisitedPlaces.empty(GEN)
        _walk(places, ("門", ("門",)), ("門", ("門",)))

        assert places.memento().paths == ()

    def test_walking_back_and_forth_keeps_one_path(self) -> None:
        """門と広場を行き来しても、つながりは 1 本のまま。"""
        places = VisitedPlaces.empty(GEN)
        _walk(places, ("門", ("広場",)), ("広場", ("門",)), ("門", ("広場",)), ("広場", ("門",)))

        assert places.memento().paths == (WalkedPath(environment_name=ENV, one_end="門", other_end="広場"),)

    def test_last_place_in_another_environment_is_not_joined(self) -> None:
        """前にいた場所が別の環境なら、同じ名前が接続先にあってもつながない。"""
        places = VisitedPlaces.empty(GEN)
        _walk(places, ("門", ("広場",)), environment_name="海辺の町")
        _walk(places, ("広場", ("門",)))

        assert places.memento().paths == ()

    def test_branches_are_one_route_per_dead_end_in_the_order_first_visited(self) -> None:
        """門から広場、塔へ歩き、広場に戻って畑へ歩くと、畑からは「畑 - 広場 - 門」「畑 - 広場 - 塔」の 2 つ。先に訪れた門の側が前。"""
        places = VisitedPlaces.empty(GEN)
        _walk(
            places,
            ("門", ("広場",)),
            ("広場", ("門", "塔", "畑")),
            ("塔", ("広場",)),
            ("広場", ("門", "塔", "畑")),
            ("畑", ("広場",)),
        )

        assert _routes(places, "畑", ("広場",)) == (("畑", "広場", "門"), ("畑", "広場", "塔"))

    def test_equally_short_routes_go_through_the_place_visited_first(self) -> None:
        """門・広場・塔・畑と四角く歩いて門に戻ると、塔へは広場の側を通る (広場を先に訪れた)。残った「塔 - 畑」は 2 語で出る。"""
        places = VisitedPlaces.empty(GEN)
        _walk(
            places,
            ("門", ("広場", "畑")),
            ("広場", ("門", "塔")),
            ("塔", ("広場", "畑")),
            ("畑", ("塔", "門")),
            ("門", ("広場", "畑")),
        )

        assert _routes(places, "門", ("広場", "畑")) == (("門", "広場", "塔"), ("門", "畑"), ("塔", "畑"))

    def test_paths_walked_in_another_environment_are_not_shown(self) -> None:
        """別の環境で門から広場へ歩いていても、この環境の門には歩いた道が出ない。"""
        places = VisitedPlaces.empty(GEN)
        _walk(places, ("門", ("広場",)), ("広場", ("門",)), environment_name="海辺の町")
        _walk(places, ("門", ("広場",)))

        assert _routes(places, "門", ("広場",)) == ()

    def test_path_left_out_of_the_routes_by_a_loop_is_added_as_two_places(self) -> None:
        """門・広場・塔を輪に歩くと、門からは「門 - 広場」「門 - 塔」に加えて、残った「広場 - 塔」が 2 語で出る。"""
        places = VisitedPlaces.empty(GEN)
        _walk(places, ("門", ("広場", "塔")), ("広場", ("門", "塔")), ("塔", ("門", "広場")), ("門", ("広場", "塔")))

        assert _routes(places, "門", ("広場", "塔")) == (("門", "広場"), ("門", "塔"), ("広場", "塔"))

    def test_paths_not_connected_to_here_are_not_shown(self) -> None:
        """門と広場を歩いたあと、離れた塔へ移されて畑まで歩くと、畑からは「畑 - 塔」だけが出て、門と広場は出ない。"""
        places = VisitedPlaces.empty(GEN)
        _walk(places, ("門", ("広場",)), ("広場", ("門",)), ("塔", ("畑",)), ("畑", ("塔",)))

        assert _routes(places, "畑", ("塔",)) == (("畑", "塔"),)

    def test_places_never_visited_do_not_appear_even_if_they_were_ways_out(self) -> None:
        """接続先に出ていただけで立ったことのない塔・畑・井戸は、どの道のりにも出ない。"""
        places = VisitedPlaces.empty(GEN)
        _walk(places, ("門", ("広場", "塔")), ("広場", ("門", "畑", "井戸")))

        routes = _routes(places, "広場", ("門", "畑", "井戸"))

        assert {name for route in routes for name in route} == {"門", "広場"}

    def test_path_joining_a_place_not_visited_is_rejected(self) -> None:
        """訪れていない場所をつなぐ記録からは作れず、VisitedPlacesValidationException を投げる。"""
        with pytest.raises(VisitedPlacesValidationException):
            VisitedPlaces(
                GEN,
                (VisitedPlace(environment_name=ENV, place="門"),),
                (WalkedPath(environment_name=ENV, one_end="門", other_end="広場"),),
            )

    def test_memento_keeps_paths_and_the_last_place(self) -> None:
        """門から広場へ歩いた記録を memento から作り直すと、つながりも最後にいた場所も残り、戻って門へ歩くと「門 - 広場」が出る。"""
        places = VisitedPlaces.empty(GEN)
        _walk(places, ("門", ("広場",)), ("広場", ("門", "塔")))

        restored = VisitedPlaces.from_memento(places.memento())

        assert restored.memento() == places.memento()
        assert _routes(restored, "塔", ("広場",)) == (("塔", "広場", "門"),)
