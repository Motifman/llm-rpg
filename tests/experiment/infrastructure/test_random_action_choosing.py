from __future__ import annotations

import random

from ai_rpg_world.experiment.infrastructure.random_action_choosing import (
    RANDOM_TEXT,
    CandidateTable,
    RandomActionChoosing,
    choose_random_call,
)

_PROMPT = """【現在地と周囲】
現在地: 鉱山会社の事務所
接続先:
  - 事務所と坑口の道 → "南の横坑口"（通行可）
オブジェクト:
  - "金庫" — 重い鉄の金庫。
同じ場所にいるプレイヤー:
  - "サヨ"

【選べる操作】
"金庫": "番号を合わせて金庫を開ける" (details.code に金庫の番号を書く), "こじ開ける"
"サヨ": "倒れている相手の持ち物を奪う" (details.item に奪う品の名前を書く)
昇降機の籠: "籠に乗り込む" (set_sub_location)
vote "誰を残すか": "サヨ", "ゲン" (choice を省くと棄権)
※ 行き先・人・品物・物は、【現在地と周囲】の "" の中の文字をそのまま引数に書く。
"""


def _tool(
    name: str,
    *arguments: str,
    required: tuple[str, ...] = (),
    details: bool = False,
    enums: dict[str, list[str]] | None = None,
) -> dict[str, object]:
    properties: dict[str, object] = {
        a: {"type": "string", **({"enum": enums[a]} if enums and a in enums else {})} for a in arguments
    }
    if details:
        properties["details"] = {"type": "object"}
    return {
        "type": "function",
        "function": {"name": name, "parameters": {"properties": properties, "required": list(required)}},
    }


class TestCandidateTable:
    """CandidateTable.read が、【選べる操作】の行を、対象の名前ごと・ツールの名前ごとの候補に読み分けることを保証する。"""

    def test_operations_are_read_under_their_target_with_the_details_they_ask_for(self) -> None:
        """「"金庫": …」の行は、金庫の下の操作として読み、「(details.code に…)」から details のキー code を読む。"""
        table = CandidateTable.read(_PROMPT)

        row = table.below("interact", "金庫")
        assert row is not None
        assert [(listed.value, listed.asked_keys) for listed in row.listed] == [
            ("番号を合わせて金庫を開ける", ("code",)),
            ("こじ開ける", ()),
        ]

    def test_line_with_the_tool_name_last_gives_the_first_value_of_that_tool(self) -> None:
        """「昇降機の籠: "籠に乗り込む" (set_sub_location)」は、set_sub_location の最初の値の候補として読み、籠を対象の行にしない。"""
        table = CandidateTable.read(_PROMPT)

        assert table.tool_values("set_sub_location") == ["籠に乗り込む"]
        assert table.below("interact", "昇降機の籠") is None

    def test_vote_line_gives_the_decision_and_its_choices(self) -> None:
        """「vote "誰を残すか": …」は、決めごとを vote の最初の値に、サヨ・ゲンをその下の値として読む。"""
        table = CandidateTable.read(_PROMPT)

        assert table.tool_values("vote") == ["誰を残すか"]
        row = table.below("vote", "誰を残すか")
        assert row is not None and [listed.value for listed in row.listed] == ["サヨ", "ゲン"]

    def test_quoted_names_before_the_table_are_read_as_scene_names(self) -> None:
        """【選べる操作】より前の "" の中の名前 (行き先・物・人) と、"" の付かない接続先の道の名前を、出てくる順に場面の名前として読む。"""
        assert CandidateTable.read(_PROMPT).scene_names == ("事務所と坑口の道", "南の横坑口", "金庫", "サヨ")

    def test_line_of_an_unknown_shape_is_kept_as_unreadable(self) -> None:
        """表の中に知らない形の行があると、読めなかった行として残す。"""
        table = CandidateTable.read(_PROMPT.replace("※", "金庫 開ける?\n※"))

        assert table.unreadable_lines == ("金庫 開ける?",)

    def test_the_shapes_the_being_writes_are_all_readable(self) -> None:
        """Being が書く 4 つの形の行と「なし」の行は、どれも読めなかった行にならない。"""
        assert CandidateTable.read(_PROMPT).unreadable_lines == ()
        assert CandidateTable.read("【選べる操作】\nなし\n※ 注記\n").unreadable_lines == ()

    def test_name_with_a_double_quote_is_read_back_unescaped(self) -> None:
        """「"錆びた" 鍵」が \\" で書かれていても、元の「"錆びた" 鍵」として読む。"""
        table = CandidateTable.read('【選べる操作】\n"\\"錆びた\\" 鍵": "回す"\n')

        row = table.below("interact", '"錆びた" 鍵')
        assert row is not None and [listed.value for listed in row.listed] == ["回す"]
        assert table.unreadable_lines == ()


class TestChooseRandomCall:
    """choose_random_call が、並ぶ候補はその行から、ほかの引数は場面の名前から選ぶことを保証する。"""

    def test_operation_under_the_chosen_target_comes_with_the_details_it_asks_for(self) -> None:
        """金庫を選んで「番号を合わせて金庫を開ける」を選ぶと、details.code に何かを書く。"""
        tools = [_tool("interact", "target", "how", required=("target",), details=True)]

        calls = [choose_random_call(random.Random(seed), _PROMPT, tools) for seed in range(40)]

        opened = [c for c in calls if c and c["arguments"].get("how") == "番号を合わせて金庫を開ける"]
        assert opened and all(
            c["arguments"]["target"] == "金庫" and "code" in c["arguments"]["details"] for c in opened
        )

    def test_fixed_values_are_chosen_from_the_enum(self) -> None:
        """話し方は、ツールの定義の enum の中から選ぶ。"""
        tools = [_tool("speak", "reach", required=("reach",), enums={"reach": ["叫ぶ"]})]

        call = choose_random_call(random.Random(0), _PROMPT, tools)

        assert call is not None and call["arguments"]["reach"] == "叫ぶ"

    def test_section_move_is_chosen_from_its_line(self) -> None:
        """set_sub_location の出入りは、籠の行の「籠に乗り込む」から選ぶ。"""
        tools = [_tool("set_sub_location", "move", required=("move",))]

        call = choose_random_call(random.Random(0), _PROMPT, tools)

        assert call == {"name": "set_sub_location", "arguments": {"move": "籠に乗り込む"}}

    def test_unlisted_required_argument_is_written_from_the_scene(self) -> None:
        """並ばない行き先は、場面の名前の中から書く。場面に名前が無ければ決まった文を書く。"""
        tools = [_tool("travel_to", "destination", required=("destination",))]

        call = choose_random_call(random.Random(0), _PROMPT, tools)
        bare = choose_random_call(random.Random(0), "【選べる操作】\nなし\n", tools)

        assert call is not None and call["arguments"]["destination"] in CandidateTable.read(_PROMPT).scene_names
        assert bare == {"name": "travel_to", "arguments": {"destination": RANDOM_TEXT}}


_CROSSROADS = """【現在地と周囲】
現在地: 中層の分岐 (初めて訪れた)
接続先:
  - 分岐と機械室の道 → "機械室"（通行可）
  - 分岐と大水門の道 → "大水門"（通行可）
  - 下層の近道 → "乗り場"（通行不可 — 水に浸かっている）
同じ場所にいるプレイヤー:
  - "サヨ"

【選べる操作】
"サヨ": "殴りかかる"
※ 行き先・人・品物・物は、【現在地と周囲】の "" の中の文字をそのまま引数に書く。
"""


def _travel_tools() -> list[dict[str, object]]:
    return [
        _tool("travel_to", "destination", required=("destination",)),
        _tool("interact", "target", "how", required=("target",)),
    ]


def _destinations(calls: list[dict[str, object] | None]) -> set[str]:
    return {c["arguments"]["destination"] for c in calls if c and c["name"] == "travel_to"}  # type: ignore[index]


class TestCandidateTableReadsThePlace:
    """CandidateTable.read が、現在地の名前と、いま通れる接続先の行き先を読むことを保証する。"""

    def test_current_place_is_read_without_the_first_visit_mark(self) -> None:
        """「現在地: 中層の分岐 (初めて訪れた)」から、印を外した「中層の分岐」を現在地として読む。"""
        assert CandidateTable.read(_CROSSROADS).here == "中層の分岐"

    def test_only_passable_destinations_are_read_in_the_order_listed(self) -> None:
        """接続先のうち（通行可）の行の → の先だけを、並んだ順に読み、通行不可の乗り場は読まない。"""
        assert CandidateTable.read(_CROSSROADS).open_destinations == ("機械室", "大水門")


class TestTravelLeansToTheGivenPlaces:
    """choose_random_call が、寄せる行き先を渡されると、travel_to の行き先をその中から選ぶことを保証する。"""

    def test_travel_goes_only_to_the_places_leaned_to(self) -> None:
        """寄せる行き先に大水門だけを渡すと、travel_to の行き先は 40 シードのどれでも大水門になる。"""
        calls = [
            choose_random_call(random.Random(seed), _CROSSROADS, _travel_tools(), lean_to=["大水門"])
            for seed in range(40)
        ]

        assert _destinations(calls) == {"大水門"}

    def test_travel_with_places_to_lean_to_weighs_as_much_as_a_listed_operation(self) -> None:
        """寄せる行き先があると、travel_to は候補を並べた操作と同じ重みで選ばれ、40 シードの半分近くになる。"""
        calls = [
            choose_random_call(random.Random(seed), _CROSSROADS, _travel_tools(), lean_to=["機械室", "大水門"])
            for seed in range(40)
        ]

        assert sum(c is not None and c["name"] == "travel_to" for c in calls) >= 12

    def test_without_places_to_lean_to_destinations_come_from_the_scene_names(self) -> None:
        """寄せる行き先が無いと、行き先は場面の名前から選び、通れない乗り場や人の名前も試す。"""
        calls = [choose_random_call(random.Random(seed), _CROSSROADS, _travel_tools()) for seed in range(200)]

        assert _destinations(calls) - {"機械室", "大水門"}


_MACHINE_ROOM = """【現在地と周囲】
現在地: 機械室 (初めて訪れた)
接続先:
  - 分岐と機械室の道 → "中層の分岐"（通行可）

【選べる操作】
なし
"""


def _ask(chooser: RandomActionChoosing, system: str, user: str) -> str | None:
    reply = chooser.choose_action(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        [_tool("travel_to", "destination", required=("destination",))],
        reasoning_off=True,
    )
    return None if reply.tool_call is None else reply.tool_call.arguments["destination"]


class TestRandomActionChoosingRemembersPlacesPerPerson:
    """RandomActionChoosing が、explores のとき、現在地に出た場所を最初の文 (system) ごとに覚え、まだ訪れていない行き先へ寄ることを保証する。"""

    def test_person_who_stood_in_the_machine_room_heads_elsewhere(self) -> None:
        """機械室を現在地に見た人は、分岐に来ると、40 シードのどれでも機械室ではなく大水門へ向かう。"""
        destinations = set()
        for seed in range(40):
            chooser = RandomActionChoosing(seed, explores=True)
            _ask(chooser, "ハル", _MACHINE_ROOM)
            destinations.add(_ask(chooser, "ハル", _CROSSROADS))

        assert destinations == {"大水門"}

    def test_places_seen_by_someone_else_do_not_count(self) -> None:
        """ハルが機械室を見ても、最初の文の違うミオは、分岐から機械室へも向かう。"""
        destinations = set()
        for seed in range(40):
            chooser = RandomActionChoosing(seed, explores=True)
            _ask(chooser, "ハル", _MACHINE_ROOM)
            destinations.add(_ask(chooser, "ミオ", _CROSSROADS))

        assert destinations == {"機械室", "大水門"}

    def test_without_explores_the_calls_are_the_same_as_choosing_without_leaning(self) -> None:
        """explores でないと、機械室を見たあとでも、40 シードのどれでも寄せない choose_random_call と同じ手を、同じ順に選ぶ。"""
        tools = [_tool("travel_to", "destination", required=("destination",))]
        for seed in range(40):
            chooser = RandomActionChoosing(seed, explores=False)
            plain = random.Random(seed)

            chosen = [_ask(chooser, "ハル", prompt) for prompt in (_MACHINE_ROOM, _CROSSROADS)]
            expected = [choose_random_call(plain, prompt, tools) for prompt in (_MACHINE_ROOM, _CROSSROADS)]

            assert chosen == [c["arguments"]["destination"] for c in expected if c]  # type: ignore[index]
