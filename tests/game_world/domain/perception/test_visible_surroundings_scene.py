"""VisibleSurroundings.scene_with が、見えているものだけを古い run の【現在地と周囲】の行の形で場面の文にし、人を人の穴で渡すことを保証する。

見え方 (明るさ、暗がり、見分けられるか) は VisibleSurroundings.seen_with の規則で決まり、場面の文はそれをそのまま文にする。
"""

from __future__ import annotations

from ai_rpg_world.being.contract import Here, PersonInText, Scene, TextWithPeople, UnidentifiedPerson
from ai_rpg_world.game_world.domain.lighting import SeesClearly, SeesNothing, SeesShapes
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.perception.nothing_in_view import NothingInView
from ai_rpg_world.game_world.domain.perception.oneself import NotDoingAnything, Oneself
from ai_rpg_world.game_world.domain.perception.surroundings import (
    Dead,
    Down,
    NeighborContents,
    PresentMonster,
    SeenMonster,
    Up,
    VisibleSurroundings,
)
from ai_rpg_world.game_world.domain.person.shown_body import BodyChange
from ai_rpg_world.game_world.domain.value_object import (
    DescriptionText,
    DisplayName,
    FatigueAmount,
    HitPoints,
    HungerAmount,
    MonsterId,
    MonsterNumber,
    SpotId,
)
from tests.game_world.domain.perception._surroundings_builders import (
    conditions,
    contents,
    distant_view,
    item,
    passage,
    person,
    thing,
)
from tests.game_world.support.world_design_for_tests import clock_wording, surroundings_texts, world_words
from tests.game_world.support.world_rules_for_tests import world_rules_for_tests

_ITEM_NAMES = {"oil_1": "ランプの油", "oil_2": "ランプの油", "rope": "縄"}


class _Names:
    def spot_name(self, spot: SpotId) -> DisplayName:
        return DisplayName(f"{spot.value} の名前")

    def item_name(self, item: ItemInstanceId) -> DisplayName:
        return DisplayName(_ITEM_NAMES[item.value])


def _scene(surroundings: VisibleSurroundings) -> Scene:
    return surroundings.scene_with(surroundings_texts(), _Names(), world_words(), clock_wording(), _ONESELF)


def _text(surroundings: VisibleSurroundings) -> str | TextWithPeople:
    here = _scene(surroundings).here
    assert here is not None and here.heading == "現在地と周囲" and here.place == "mine_depths"
    return here.text


_TOP = "  mine_depths の説明\n雰囲気: 明るさ: 明るい / 気温: 過ごしやすい"
_NO_OBJECTS = "オブジェクト: (ここには何も無い)"
_NO_PEOPLE = "同じ場所にいるプレイヤー: (他のプレイヤーはこのスポットにいない)"
_BODY = "身体の状態:\n  HP: 良好（100/100）\n  空腹: 問題なし（0/100）\n  疲労: 問題なし（0/100）"
_ONESELF = Oneself(
    belongings=(),
    hp=HitPoints(current=100, maximum=100),
    hunger=HungerAmount(0),
    hunger_rule=world_rules_for_tests().hunger,
    fatigue=FatigueAmount(0),
    fatigue_limit=FatigueAmount(100),
    fatigue_felt=None,
    change=BodyChange(hp=0, hunger=0, fatigue=0),
    status_effects=(),
    doing=NotDoingAnything(),
    ballots=(),
)


class TestClearSight:
    """明るいとき、場所の説明・雰囲気・接続先・オブジェクト・落ちている品物・人が、古い run の行の形で場面の文に出ることを保証する。"""

    def test_everything_seen_is_written_in_order(self) -> None:
        """説明、雰囲気、接続先 (通路ごと)、オブジェクト (見た目つきは括弧に入れる)、品物 (同じ名前は数を添える)、人の順に並ぶ。"""
        safe = thing("金庫", look=DescriptionText("扉は固く閉じている"))
        desk = thing("机")
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(),
            contents(
                objects=(safe, desk),
                passages=(passage("to_well", to="well"), passage("to_smithy", to="smithy")),
                ground_items=(item("oil_1"), item("rope"), item("oil_2")),
                people=(person(1),),
            ),
            conditions(),
        )

        assert _text(surroundings) == TextWithPeople(
            template="\n".join(
                (
                    _TOP,
                    "接続先:",
                    '  - "to_well の通路" → "well の名前"（通行可）',
                    '  - "to_smithy の通路" → "smithy の名前"（通行可）',
                    "オブジェクト:",
                    '  - "金庫" (扉は固く閉じている) — 金庫 の説明',
                    '  - "机" — 机 の説明',
                    "落ちている品物:",
                    "- ランプの油 ×2",
                    "- 縄",
                    "同じ場所にいるプレイヤー:",
                    '  - "{person_1}"',
                    _BODY,
                )
            ),
            people={"person_1": PersonInText(handle=1, appearance="1 番の見た目", visible_name=None)},
        )

    def test_closed_passage_says_why_it_cannot_be_passed(self) -> None:
        """通れない状態の通路は「通行不可 — 状態の名前」と書く。"""
        flooded = passage("to_well", to="well", state="closed")

        surroundings = VisibleSurroundings.seen_with(SeesClearly(), contents(passages=(flooded,)), conditions())

        assert '  - "to_well の通路" → "well の名前"（通行不可 — 閉じている）' in str(_text(surroundings))

    def test_one_way_passage_coming_in_is_not_a_way_out(self) -> None:
        """ここへ入ってくるだけの一方通行の通路は、接続先に出ない。そこからは出られないため。"""
        coming_in = passage("chute", at="well", to="mine_depths", two_way=False)

        surroundings = VisibleSurroundings.seen_with(SeesClearly(), contents(passages=(coming_in,)), conditions())

        assert _text(surroundings) == f"{_TOP}\n{_NO_OBJECTS}\n{_NO_PEOPLE}\n{_BODY}"

    def test_each_passage_to_the_same_spot_has_its_own_line(self) -> None:
        """同じ場所へ続く通路が 2 本あると、接続先は通路ごとに 2 行になる。古い run の接続先と同じ。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(), contents(passages=(passage("upper", to="well"), passage("lower", to="well"))), conditions()
        )

        assert _text(surroundings) == "\n".join(
            (
                _TOP,
                "接続先:",
                '  - "upper の通路" → "well の名前"（通行可）',
                '  - "lower の通路" → "well の名前"（通行可）',
                _NO_OBJECTS,
                _NO_PEOPLE,
                _BODY,
            )
        )

    def test_scene_without_objects_says_there_is_nothing(self) -> None:
        """明るくて物も人も無い場面は、どちらの節も消さず「(ここには何も無い)」「(他のプレイヤーはこのスポットにいない)」と書き、人の穴の無い文字のまま渡る。"""
        surroundings = VisibleSurroundings.seen_with(SeesClearly(), contents(), conditions())

        assert _text(surroundings) == f"{_TOP}\n{_NO_OBJECTS}\n{_NO_PEOPLE}\n{_BODY}"

    def test_braces_in_names_stay_as_letters(self) -> None:
        """物の名前や見た目に括弧があっても、人の穴にはならず、文字のまま出る。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(), contents(objects=(thing("{札}", look=DescriptionText("{読めない}")),)), conditions()
        )

        assert (
            _text(surroundings)
            == f'{_TOP}\nオブジェクト:\n  - "{{札}}" ({{読めない}}) — {{札}} の説明\n{_NO_PEOPLE}\n{_BODY}'
        )


def _people_lines(surroundings: VisibleSurroundings) -> list[str]:
    text = _text(surroundings)
    assert isinstance(text, TextWithPeople)
    lines = text.template.splitlines()
    return lines[lines.index("同じ場所にいるプレイヤー:") : lines.index("身体の状態:")]


class TestPeopleHere:
    """ここにいる人が、古い run の「同じ場所にいるプレイヤー:」の節に 1 人 1 行で、世界の見た状態 (疲れの様子、倒れている、死んでいる) と、倒れた人の持ち物を添えて出ることを保証する。"""

    def test_tired_person_shows_the_look_in_parentheses(self) -> None:
        """疲れの見た目「疲れている」を持つ起きている人は、名前の行に「(疲れている)」が付き、手の持ち物は書かない。"""
        tired = person(1, held=(item("rope"),), condition=Up(looks=(DisplayName("疲れている"),)))

        surroundings = VisibleSurroundings.seen_with(SeesClearly(), contents(people=(tired,)), conditions())

        assert _people_lines(surroundings) == ["同じ場所にいるプレイヤー:", '  - "{person_1}" (疲れている)']

    def test_each_look_has_its_own_parentheses(self) -> None:
        """疲れと毒の見た目を持つ人は、名前の行に「(疲れている) (青ざめて、脂汗をかいている)」と並ぶ。"""
        sick = person(1, condition=Up(looks=(DisplayName("疲れている"), DisplayName("青ざめて、脂汗をかいている"))))

        surroundings = VisibleSurroundings.seen_with(SeesClearly(), contents(people=(sick,)), conditions())

        assert _people_lines(surroundings)[1] == '  - "{person_1}" (疲れている) (青ざめて、脂汗をかいている)'

    def test_fallen_person_shows_what_is_still_carried(self) -> None:
        """倒れている人は「(倒れて動かない)」に続けて、荷の中まで含めた持ち物を「持ち物:」のあとに「、」でつないで書く。"""
        fallen = person(1, held=(item("rope"),), carried=(item("oil_1"),), condition=Down())

        surroundings = VisibleSurroundings.seen_with(SeesClearly(), contents(bodies=(fallen,)), conditions())

        assert _people_lines(surroundings)[1] == '  - "{person_1}" (倒れて動かない) 持ち物: 縄、ランプの油'

    def test_fallen_person_with_nothing_is_empty_handed(self) -> None:
        """何も持たずに倒れている人は「持ち物: なし」と書く。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(), contents(bodies=(person(1, condition=Down()),)), conditions()
        )

        assert _people_lines(surroundings)[1] == '  - "{person_1}" (倒れて動かない) 持ち物: なし'

    def test_dead_person_says_so_with_what_is_carried(self) -> None:
        """死んでいる人は「(死亡している)」に続けて持ち物を書く。"""
        dead = person(1, carried=(item("rope"),), condition=Dead())

        surroundings = VisibleSurroundings.seen_with(SeesClearly(), contents(bodies=(dead,)), conditions())

        assert _people_lines(surroundings)[1] == '  - "{person_1}" (死亡している) 持ち物: 縄'

    def test_fallen_person_in_the_dark_says_nothing_about_belongings(self) -> None:
        """薄暗くて持ち物が見えないとき、倒れている人に「持ち物: なし」を書かない。持っていないことと取り違えないため。"""
        fallen = person(1, carried=(item("rope"),), condition=Down())

        surroundings = VisibleSurroundings.seen_with(SeesShapes(), contents(bodies=(fallen,)), conditions())

        assert _people_lines(surroundings)[1] == '  - "{person_1}" (倒れて動かない)'

    def test_standing_people_come_before_the_fallen(self) -> None:
        """起きている人を先に、倒れている人をあとに並べ、穴の番号もその順に振る。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(), contents(people=(person(1),), bodies=(person(2, condition=Down()),)), conditions()
        )

        text = _text(surroundings)

        assert isinstance(text, TextWithPeople)
        assert _people_lines(surroundings)[1:] == ['  - "{person_1}"', '  - "{person_2}" (倒れて動かない) 持ち物: なし']
        assert [text.people[key] for key in ("person_1", "person_2")] == [
            PersonInText(handle=1, appearance="1 番の見た目", visible_name=None),
            PersonInText(handle=2, appearance="2 番の見た目", visible_name=None),
        ]


class TestInTheDark:
    """暗いときに場面に出るものが、VisibleSurroundings の見え方の規則どおりになることを保証する。"""

    def test_shapes_show_people_unidentified_and_say_the_dark_hides_objects(self) -> None:
        """薄暗くて見える物が無いとき、オブジェクトは「暗くて何も見えない」と書き、人は見分けのつかない人の穴で出て、品物は出ない。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesShapes(),
            contents(objects=(thing("机"),), ground_items=(item("rope"),), people=(person(1),)),
            conditions(),
        )

        assert _text(surroundings) == TextWithPeople(
            template=f'{_TOP}\nオブジェクト: (暗くて何も見えない。灯りが要る)\n同じ場所にいるプレイヤー:\n  - "{{person_1}}"\n{_BODY}',
            people={"person_1": UnidentifiedPerson()},
        )

    def test_pitch_dark_hides_description_and_warns_that_more_may_be_hidden(self) -> None:
        """真っ暗なとき、説明の代わりに何も見えないことを書き、暗くても見える物の前に、ほかの物が隠れているかもしれないと書く。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesNothing(),
            contents(
                objects=(thing("机"), thing("光る苔", seen_in_dark=True)),
                passages=(passage("to_well", to="well"),),
                people=(person(1),),
            ),
            conditions(),
        )

        assert _text(surroundings) == "\n".join(
            (
                "  真っ暗で、何も見えない。",
                "雰囲気: 明るさ: 明るい / 気温: 過ごしやすい",
                "接続先:",
                '  - "to_well の通路" → "well の名前"（通行可）',
                "オブジェクト:",
                "  (暗い。灯りがなければ、見えるのはこれだけ)",
                '  - "光る苔" — 光る苔 の説明',
                _NO_PEOPLE,
                _BODY,
            )
        )


_ROOFS = distant_view("谷の向こうに村の屋根が見える")
_SMOKE = distant_view("村の方角から黒い煙が上がっている")
_FIRE = distant_view("村の方角に火の手が上がっている", seen_in_dark=True)


class TestDistantViews:
    """いまの遠景が「遠くに見えるもの:」の節に書いた順で出て、真っ暗なときは暗くても見える印のある遠景だけが出ることを保証する。"""

    def test_views_are_listed_after_destinations_in_order(self) -> None:
        """明るいとき、遠景は接続先の後に「遠くに見えるもの:」の見出しで、1 つ 1 行、渡された順に出る。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(),
            contents(passages=(passage("to_well", to="well"),), distant_views=(_ROOFS, _SMOKE)),
            conditions(),
        )

        assert _text(surroundings) == "\n".join(
            (
                _TOP,
                "接続先:",
                '  - "to_well の通路" → "well の名前"（通行可）',
                "遠くに見えるもの:",
                "  - 谷の向こうに村の屋根が見える",
                "  - 村の方角から黒い煙が上がっている",
                _NO_OBJECTS,
                _NO_PEOPLE,
                _BODY,
            )
        )

    def test_no_views_writes_no_section(self) -> None:
        """遠景が 1 つも無いとき、「遠くに見えるもの:」の見出しも出さない。遠景を書いていない世界のプロンプトを変えないため。"""
        surroundings = VisibleSurroundings.seen_with(SeesClearly(), contents(), conditions())

        assert "遠くに見えるもの" not in str(_text(surroundings))

    def test_views_are_seen_in_shapes(self) -> None:
        """暗い (人影しか見分けられない) ときも、場所の説明と同じく、印の無い遠景が出る。遠景を隠すのは真っ暗のときだけ。"""
        surroundings = VisibleSurroundings.seen_with(SeesShapes(), contents(distant_views=(_ROOFS,)), conditions())

        assert "遠くに見えるもの:\n  - 谷の向こうに村の屋根が見える" in str(_text(surroundings))

    def test_pitch_dark_hides_views_without_the_mark(self) -> None:
        """真っ暗なとき、暗くても見える印の無い遠景だけなら、「何も見えない」と書く場面に遠景も見出しも出ない。"""
        surroundings = VisibleSurroundings.seen_with(SeesNothing(), contents(distant_views=(_ROOFS,)), conditions())

        assert "遠くに見えるもの" not in str(_text(surroundings))

    def test_pitch_dark_shows_only_views_seen_in_dark(self) -> None:
        """真っ暗なとき、屋根 (印なし) と火の手 (暗くても見える) を書くと、火の手だけが出る。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesNothing(), contents(distant_views=(_ROOFS, _FIRE)), conditions()
        )

        assert surroundings.distant_views == (DescriptionText("村の方角に火の手が上がっている"),)

    def test_pitch_dark_scene_lists_views_seen_in_dark_after_saying_nothing_is_seen(self) -> None:
        """真っ暗で印のある遠景があると、「真っ暗で、何も見えない。」の場面にも「遠くに見えるもの:」の節が出て、火の手だけが並ぶ。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesNothing(), contents(distant_views=(_ROOFS, _FIRE)), conditions()
        )

        assert _text(surroundings) == "\n".join(
            (
                "  真っ暗で、何も見えない。",
                "雰囲気: 明るさ: 明るい / 気温: 過ごしやすい",
                "遠くに見えるもの:",
                "  - 村の方角に火の手が上がっている",
                "オブジェクト: (暗くて何も見えない。灯りが要る)",
                _NO_PEOPLE,
                _BODY,
            )
        )

    def test_clear_sight_shows_views_with_and_without_the_mark(self) -> None:
        """明るいとき、屋根 (印なし) と火の手 (暗くても見える) の両方が、書いた順に出る。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(), contents(distant_views=(_ROOFS, _FIRE)), conditions()
        )

        assert surroundings.distant_views == (
            DescriptionText("谷の向こうに村の屋根が見える"),
            DescriptionText("村の方角に火の手が上がっている"),
        )

    def test_views_come_after_the_people_seen_next_door_and_before_objects(self) -> None:
        """隣 (井戸) に人が見えて遠景もあるとき、隣の人を添えた接続先の行の後に「遠くに見えるもの:」の節が、その後にオブジェクトが並ぶ。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(),
            contents(passages=(passage("to_well", to="well"),), distant_views=(_ROOFS,)),
            conditions(),
            neighbors=(NeighborContents(spot=SpotId("well"), people=(person(1),), bodies=()).seen_with(SeesClearly()),),
        )

        assert _text(surroundings) == TextWithPeople(
            template="\n".join(
                (
                    _TOP,
                    "接続先:",
                    '  - "to_well の通路" → "well の名前"（通行可）  well の名前に、{person_1}の姿が見える',
                    "遠くに見えるもの:",
                    "  - 谷の向こうに村の屋根が見える",
                    _NO_OBJECTS,
                    _NO_PEOPLE,
                    _BODY,
                )
            ),
            people={"person_1": PersonInText(handle=1, appearance="1 番の見た目", visible_name=None)},
        )

    def test_braces_in_a_view_stay_as_letters(self) -> None:
        """遠景の文に括弧があっても、人の穴にはならず、文字のまま出る。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(), contents(distant_views=(distant_view("{旗}が見える"),)), conditions()
        )

        assert (
            _text(surroundings)
            == f"{_TOP}\n遠くに見えるもの:\n  - {{旗}}が見える\n{_NO_OBJECTS}\n{_NO_PEOPLE}\n{_BODY}"
        )


_FIRE_DOOR = DescriptionText("北の坑道と南の坑道を仕切る重い鉄の防火扉。")


class TestPassageDescriptions:
    """説明を書いた通路だけ、接続先の行の後ろに「— 説明」が付き、場所の説明が見えない暗さでは付かないことを保証する。"""

    def test_described_passage_ends_its_line_with_the_description(self) -> None:
        """説明のある通路の行は、物の行と同じく「 — 説明」で終わる。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(), contents(passages=(passage("fire_door", to="well", description=_FIRE_DOOR),)), conditions()
        )

        assert (
            '  - "fire_door の通路" → "well の名前"（通行可） — 北の坑道と南の坑道を仕切る重い鉄の防火扉。'
            in str(_text(surroundings)).splitlines()
        )

    def test_undescribed_passage_keeps_the_line_without_a_dash(self) -> None:
        """説明の無い通路の行は、名前・行き先・通れるかだけで終わり、「 — 」を付けない。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(),
            contents(
                passages=(passage("to_well", to="well"), passage("fire_door", to="smithy", description=_FIRE_DOOR))
            ),
            conditions(),
        )

        assert str(_text(surroundings)).splitlines()[2:5] == [
            "接続先:",
            '  - "to_well の通路" → "well の名前"（通行可）',
            '  - "fire_door の通路" → "smithy の名前"（通行可） — 北の坑道と南の坑道を仕切る重い鉄の防火扉。',
        ]

    def test_closed_described_passage_says_why_before_the_description(self) -> None:
        """通れない状態の説明つきの通路は、「通行不可 — 状態の名前」の後ろに説明が付く。"""
        closed = passage("fire_door", to="well", state="closed", description=_FIRE_DOOR)

        surroundings = VisibleSurroundings.seen_with(SeesClearly(), contents(passages=(closed,)), conditions())

        assert (
            '  - "fire_door の通路" → "well の名前"（通行不可 — 閉じている） — 北の坑道と南の坑道を仕切る重い鉄の防火扉。'
            in str(_text(surroundings)).splitlines()
        )

    def test_description_is_shown_in_shapes_like_the_spot_description(self) -> None:
        """薄暗くて場所の説明が見えるときは、通路の説明も付く。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesShapes(), contents(passages=(passage("fire_door", to="well", description=_FIRE_DOOR),)), conditions()
        )

        assert "（通行可） — 北の坑道と南の坑道を仕切る重い鉄の防火扉。" in str(_text(surroundings))

    def test_pitch_dark_shows_the_way_but_not_its_description(self) -> None:
        """真っ暗なとき、場所の説明と同じく通路の説明も出さず、接続先の行は名前・行き先・通れるかだけになる。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesNothing(), contents(passages=(passage("fire_door", to="well", description=_FIRE_DOOR),)), conditions()
        )

        assert '  - "fire_door の通路" → "well の名前"（通行可）' in str(_text(surroundings)).splitlines()
        assert "防火扉。" not in str(_text(surroundings))

    def test_description_comes_before_the_people_seen_beyond(self) -> None:
        """説明つきの通路の向こうに人が見えるとき、説明の後ろに「{隣の場所}に、〜の姿が見える」が付く。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(),
            contents(passages=(passage("fire_door", to="well", description=_FIRE_DOOR),)),
            conditions(),
            neighbors=(NeighborContents(spot=SpotId("well"), people=(person(1),), bodies=()).seen_with(SeesClearly()),),
        )

        text = _text(surroundings)
        assert isinstance(text, TextWithPeople)
        assert (
            '  - "fire_door の通路" → "well の名前"（通行可） — 北の坑道と南の坑道を仕切る重い鉄の防火扉。  well の名前に、{person_1}の姿が見える'
            in text.template.splitlines()
        )


def _beast(*, dead: bool = False) -> PresentMonster:
    return PresentMonster(
        SeenMonster(
            monster=MonsterId("beast_1"),
            called=DisplayName("坑道の獣 (1)"),
            description=DescriptionText("坑道の闇に棲みついた、熊ほどの大きさの獣。"),
            health=DescriptionText("無傷"),
            doing=DescriptionText("眠っている"),
            dead=dead,
        ),
        MonsterNumber(1),
    )


class TestMonsterDescriptions:
    """獣の行に獣の種類の説明が「— 説明」で付くのは、獣を見分けられる明るさのときだけであることを保証する。"""

    def test_clearly_seen_monster_line_ends_with_its_description(self) -> None:
        """明るいとき、獣の行は呼び名・傷の具合・していることの後ろに「 — 説明」が付く。"""
        surroundings = VisibleSurroundings.seen_with(SeesClearly(), contents(monsters=(_beast(),)), conditions())

        assert (
            '  - "坑道の獣 (1)" (無傷、眠っている) — 坑道の闇に棲みついた、熊ほどの大きさの獣。'
            in str(_text(surroundings)).splitlines()
        )

    def test_dead_monster_line_ends_with_its_description(self) -> None:
        """死んだ獣の行にも、何の死骸かが分かるように説明が付く。"""
        surroundings = VisibleSurroundings.seen_with(
            SeesClearly(), contents(monsters=(_beast(dead=True),)), conditions()
        )

        assert (
            '  - "坑道の獣 (1)" (死んでいる) — 坑道の闇に棲みついた、熊ほどの大きさの獣。'
            in str(_text(surroundings)).splitlines()
        )

    def test_monster_in_shapes_does_not_leak_what_it_is(self) -> None:
        """薄暗くて獣を見分けられないとき、行は「暗がりに何かがいる」だけで、呼び名も説明も出ない。"""
        surroundings = VisibleSurroundings.seen_with(SeesShapes(), contents(monsters=(_beast(),)), conditions())

        text = str(_text(surroundings))
        assert "  - 暗がりに何かがいる" in text.splitlines()
        assert "熊ほどの大きさ" not in text


class TestNothingInView:
    """見ている場所が無い人 (倒れている、移動中など) の場面を保証する。"""

    def test_nothing_in_view_gives_an_empty_scene(self) -> None:
        """何も見えていない人には、説明の無い空の場面を渡す。"""
        assert (
            NothingInView().scene_with(surroundings_texts(), _Names(), world_words(), clock_wording(), _ONESELF)
            == Scene()
        )


def test_scene_is_the_place_here() -> None:
    """場面の文は「現在地と周囲」の見出しと場所の名前を持つ「いまいる場所」で渡り、ほかの説明と知らせは空のまま渡る。"""
    scene = _scene(VisibleSurroundings.seen_with(SeesClearly(), contents(), conditions()))

    assert scene == Scene(
        here=Here(
            place="mine_depths",
            heading="現在地と周囲",
            text=f"{_TOP}\n{_NO_OBJECTS}\n{_NO_PEOPLE}\n{_BODY}",
            ways_out=(),
        )
    )
