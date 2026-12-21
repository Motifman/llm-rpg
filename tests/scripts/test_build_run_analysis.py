"""scripts/build_run_analysis.py が、run の記録だけから、数字と表の入った 1 枚の HTML を作ることを保証する。"""

from __future__ import annotations

import json
import re
import sqlite3
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from scripts.build_run_analysis import main
from scripts.run_scenario_experiment import main as run_experiment

from ai_rpg_world.being.contract import (
    UNKNOWN,
    EnvironmentNotice,
    Observation,
    ObservedTime,
    OccurrenceOrder,
    SeenOrHeard,
)
from ai_rpg_world.being.contract.observation import Route
from ai_rpg_world.being.contract_json.observation_json import observation_to_json
from ai_rpg_world.experiment.infrastructure import game_world_run, run_analysis
from ai_rpg_world.experiment.infrastructure.random_action_choosing import RandomActionChoosing
from ai_rpg_world.experiment.infrastructure.recorded_end_state import EndOfPerson, Fate, with_who_left_early
from tests.support.recorded_run_files import (
    CHOOSING,
    WRITING,
    change_call,
    forgotten,
    record_run,
    result,
    rewrite_rows,
    told,
)


class _Page(HTMLParser):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.links: list[str] = []
        self.tags: list[str] = []
        self.outside: list[str] = []
        self.words: list[str] = []
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        for name, value in attrs:
            if name == "id":
                self.ids.append(value or "")
            if name == "href" and value is not None and value.startswith("#"):
                self.links.append(value[1:])
            elif name in ("src", "href"):
                self.outside.append(value or "")

    def handle_data(self, data: str) -> None:
        if self.tags[-1] not in ("style", "script"):
            self.words.append(data)

    @property
    def text(self) -> str:
        return "".join(self.words)


def _lines(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").split("\n") if line]


def _noticed(text: str, *, route: Route, wakes: bool | None, world_round: int = 1) -> dict[str, Any]:
    observation = Observation(
        body=text,
        route=route,
        time=ObservedTime(display=f"{world_round} 日目"),
        subject_is_self=False,
        subject_name=UNKNOWN,
        source=UNKNOWN,
        place=UNKNOWN,
        addressed_to_self=UNKNOWN,
        wants_wake=wakes,
        order=OccurrenceOrder(environment="w", value=world_round - 1),
    )
    return {"perception": {"turn": 1, "observation": observation_to_json(observation)}}


def _keep_states(path: Path, table: str, states: list[tuple[str, dict[str, Any]]]) -> None:
    connection = sqlite3.connect(path)
    connection.execute(f"CREATE TABLE {table} (kind TEXT, state TEXT)")
    connection.executemany(f"INSERT INTO {table} VALUES (?, ?)", [(kind, json.dumps(state)) for kind, state in states])
    connection.commit()
    connection.close()


def _keep_memory(run: Path, being_id: str, experiences: list[dict[str, Any]]) -> None:
    state = {"being_id": being_id, "experiences": experiences}
    _keep_states(run / "beings.sqlite", "being_state", [("short_term_memory", state)])


def _html(run: Path, *options: str) -> str:
    assert main([str(run), *options]) == 0
    return (run / "analysis.html").read_text(encoding="utf-8")


def _page(run: Path, *options: str) -> _Page:
    return _Page(_html(run, *options))


def _prompt(*events: str) -> dict[str, Any]:
    lines = "\n".join(f"- [1 日目] {event}" for event in events)
    content = f"【直近の出来事】\n{lines}\n\n【メモ】\n(なし)"
    messages = [{"role": "user", "content": content}]
    return {"messages": messages, "system_prompt_id": None, "toolset_id": None}


def _speaking(text: str, **arguments: Any) -> dict[str, Any]:
    return {"name": "speak", "arguments": {"content": text, **arguments}}


class TestThePageOfAPlayedRun:
    """入口から回したスタブの run の画面が、決まった並びで、1 枚で読めることを保証する。"""

    def test_page_reads_from_the_overview_down_to_every_hand(self, tmp_path: Path) -> None:
        """画面は、概要、出来事の流れ、見どころ、詳しい数字、すべての手の順に並び、手の数、終わり方、人の終わりが入る。"""
        run = tmp_path / "r"
        run_experiment(["--profile", "smoke_stub_game_world", "--out", str(run), "--max-world-ticks", "1"])

        page = _page(run)

        order = [name for name in page.ids if name in ("top", "nagare", "midokoro", "suji", "te")]
        assert order == ["top", "nagare", "midokoro", "suji", "te"]
        assert "手の数4 手 (4 人)" in page.text.partition("詳しい数字")[2]
        assert "行えた手4 / 4 手 (100%)" in page.text
        assert "巡りの上限まで回った" in page.text
        assert page.text.count("終わり: 決着なし") == 4

    def test_overview_keeps_only_what_tells_how_the_run_went(self, tmp_path: Path) -> None:
        """概要には、シナリオ、モデル、回った巡り、終わり方、費用、時間、行えた手と断られた手だけがあり、commit などは詳しい数字にある。"""
        text = _page(record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()})).text

        overview, _, rest = text.partition("出来事の流れ")
        for name in ("シナリオの hash", "commit", "profile"):
            assert name not in overview and name in rest

    def test_refused_choices_add_up_to_what_the_run_counted(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """でたらめに選ぶスタブで回した run では、失敗の欄の数が、run_end の数えた断られた手と選び間違いの数に合う。"""
        monkeypatch.setattr(
            game_world_run, "MurmuringActionChoosing", lambda: RandomActionChoosing(seed=0, explores=True)
        )
        run = tmp_path / "r"
        run_experiment(["--profile", "smoke_stub_game_world", "--out", str(run), "--max-world-ticks", "3"])

        text = _page(run).text

        ending = json.loads((run / "trace.jsonl").read_text(encoding="utf-8").strip().split("\n")[-1])["payload"]
        rows = [json.loads(line)["result"] for line in _lines(run / "prompt_dataset" / "turn_results.jsonl")]
        own = sum(row["outcome"] == "OWN_TOOL_REFUSED" for row in rows)
        counted = ending["refused_actions"]["total"] + ending["misfit_choices"]["total"] + own
        assert counted > 0
        assert f"断られた手と選び間違い: {counted} / {len(rows)} 手" in text

    def test_page_needs_nothing_from_outside(self, tmp_path: Path) -> None:
        """外のファイルを読む src や href は無く、外との通信を禁じる印が付き、押す先はすべて同じ画面の中にある。"""
        text = _html(record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()}))

        page = _Page(text)

        assert page.outside == []
        assert "Content-Security-Policy\" content=\"default-src 'none';" in text
        assert set(page.links) <= set(page.ids)

    def test_parts_for_the_ai_are_visibly_unwritten(self, tmp_path: Path) -> None:
        """AI が書く 4 つの欄は、空ではなく、まだ書いていないと書いてある。"""
        page = _page(record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()}))

        for title in ("どんな run だったか", "転機", "面白かった所", "直したい所"):
            assert f"{title}まだ書いていない" in page.text


class TestWhatAgentsSawAndSaid:
    """エージェントの文を、壊さず、画面の部品にせずに載せることを保証する。"""

    def test_markup_in_the_texts_stays_text(self, tmp_path: Path) -> None:
        """発言、心の声、プロンプト、道具の名前に HTML の記号があっても、タグにならず、書いたとおりの文で出る。"""
        evil = "</script><img src=x onerror=alert(1)>&amp;\"'"
        run = record_run(tmp_path / "r", {"a": CHOOSING}, {"a": {**result(), "noticed": evil}})
        change_call(
            run,
            "a",
            character_name=evil,
            prompt=_prompt(evil),
            output={"name": evil, "arguments": {"content": evil, "inner_thought": evil}},
        )

        text = _html(run)

        page = _Page(text)
        assert "img" not in page.tags
        assert (page.tags.count("script"), text.count("</script>")) == (2, 2)
        assert f"「{evil}」" in page.text and f"心の声{evil}" in page.text and f"本人に出た文{evil}" in page.text

    def test_whole_prompt_can_be_put_back_together(self, tmp_path: Path) -> None:
        """手ごとのプロンプトは行の番号で持ち、番号をたどると、U+2028 を含む文も送ったとおりの全文に戻る。"""
        run = record_run(tmp_path / "r", {"a": CHOOSING, "b": CHOOSING}, {}, system="指示\n指示の 2 行目")
        prompt = _prompt("鐘が\u2028鳴った。", "鐘が\u2028鳴った。")
        change_call(run, "b", prompt=prompt)

        found = re.search(r'id="prompts">(.*?)</script>', _html(run), flags=re.DOTALL)

        assert found is not None
        prompts = json.loads(found.group(1))
        texts = {name: "\n".join(prompts["lines"][i] for i in at) for name, at in prompts["texts"].items()}
        assert texts["te1-system"] == "指示\n指示の 2 行目"
        assert texts["te2-user"] == prompt["messages"][0]["content"]

    def test_only_what_is_new_since_the_last_hand_is_listed(self, tmp_path: Path) -> None:
        """手には、同じ人の前の手のあとに増えた出来事だけが出て、自分の行動の行は出ない。"""
        run = record_run(tmp_path / "r", {"a": CHOOSING, "b": CHOOSING}, {})
        change_call(run, "a", prompt=_prompt("鐘が鳴った。"))
        change_call(run, "b", prompt=_prompt("鐘が鳴った。", "[行動] 待った", "雨が降りだした。"))

        second = _page(run).text.rpartition("この手の前に知ったこと")[2]

        assert "雨が降りだした。" in second
        assert "鐘が鳴った。" not in second and "[行動]" not in second

    def test_words_said_with_the_action_are_not_something_learned(self, tmp_path: Path) -> None:
        """前の手に添えて言った一言の行は、知ったことに出ない。同じ言葉で始まるほかの出来事と、言った数より多い同じ文は残る。"""
        said = "あなたは言った: 「先に行く」"
        results = {"a": {**result(), "said": [said]}, "b": result()}
        run = record_run(tmp_path / "r", {"a": CHOOSING, "b": CHOOSING}, results)
        change_call(run, "a", prompt=_prompt("鐘が鳴った。"))
        other = f"{said}と看板に書いてある。"
        change_call(run, "b", prompt=_prompt("鐘が鳴った。", said, "[行動] 待った", other, said))

        assert run_analysis.analyze_run(run).hands[1].learned == [f"[1 日目] {other}", f"[1 日目] {said}"]

    def test_only_the_words_of_the_same_person_are_left_out(self, tmp_path: Path) -> None:
        """アンとベンが交互に一言を添えて動くと、どの手からも、その人が前の手で言った一言だけが除かれ、もう 1 人の一言は残る。"""
        words = {name: f"「{name} の手の一言」と声がした。" for name in "abcd"}
        results = {name: {**result(), "said": [said]} for name, said in words.items()}
        run = record_run(tmp_path / "r", dict.fromkeys("abcdef", CHOOSING), results)
        for at, name in enumerate("abcdef"):
            person = ("アン", "ベン")[at % 2]
            heard = [words[one] for one in "abcd"[: at // 2 * 2]]
            change_call(run, name, being_id=person, character_name=person, prompt=_prompt("鐘が鳴った。", *heard))

        learned = [hand.learned for hand in run_analysis.analyze_run(run).hands]

        others = [f"[1 日目] {words[name]}" for name in "badc"]
        assert learned == [["[1 日目] 鐘が鳴った。"]] * 2 + [[other] for other in others]

    def test_hand_whose_events_do_not_continue_is_marked(self, tmp_path: Path) -> None:
        """前の手の出来事が 1 つも残っていない手には、あいだの出来事が出ていないことがあると書き、記録の欠けに数える。"""
        run = record_run(tmp_path / "r", {"a": CHOOSING, "b": CHOOSING}, {})
        change_call(run, "a", prompt=_prompt("鐘が鳴った。"))
        change_call(run, "b", prompt=_prompt("雨が降りだした。"))

        assert "前の手から出来事がつながらない手: 1 / 2 手 (50%) 1 巡り目 エイダ" in _page(run).text

    def test_event_known_to_half_of_the_people_is_listed_once(self, tmp_path: Path) -> None:
        """人の半分以上が知った出来事は、最初に知った手への印つきで 1 度だけ並び、1 人だけが知ったことと発言は並ばない。"""
        run = record_run(tmp_path / "r", {name: CHOOSING for name in "abcd"}, {})
        heard = {
            "a": ["門が開いた。", "ベンが「行こう」と言った。"],
            "b": ["門が開いた。", "ベンが「行こう」と言った。"],
            "c": ["足をくじいた。"],
            "d": [],
        }
        for name, events in heard.items():
            change_call(
                run, name, being_id=name, character_name=name, prompt=_prompt(*events), output=_speaking("行こう")
            )

        listed = _page(run).text.partition("同じ文がほかにもある出来事は除く。")[2].partition("転機")[0]

        assert listed == "1 巡り目[1 日目] 門が開いた。2 / 4 人、知って最初の手: 1 巡り目 a"


class TestWhereTheRunTurned:
    """目立つ出来事、死亡、結末が、シナリオの言葉に頼らず記録から出ることを保証する。"""

    def test_notice_that_wakes_people_stands_out_and_is_starred(self, tmp_path: Path) -> None:
        """世界が手を止めさせるつもりで知らせた出来事は、1 人にしか届かなくても目立つ出来事に並び、起きた巡りの ★ から飛べる。"""
        run = record_run(tmp_path / "r", dict.fromkeys("ab", CHOOSING), {})
        for name in "ab":
            change_call(run, name, being_id=name, character_name=name, prompt=_prompt("ベンが門を眺めている。"))
        experiences = [
            _noticed("ベンが門を眺めている。", route=SeenOrHeard(), wakes=False),
            {"attempt": {}},
            _noticed("山が崩れた。", route=EnvironmentNotice(), wakes=True, world_round=3),
            _noticed("夜になった。", route=EnvironmentNotice(), wakes=False, world_round=3),
        ]
        _keep_memory(run, "a", experiences)

        page = _page(run)

        outstanding, _, others = page.text.partition("全員が知ったものだけを並べた。")[2].partition("ほかの出来事")
        assert outstanding.startswith("3 巡り目[3 日目] 山が崩れた。1 / 2 人")
        assert "ベンが門を眺めている。" not in outstanding and "ベンが門を眺めている。" in others
        assert "夜になった。" not in outstanding
        assert "3★" in page.text and page.links.count("dekigoto1") == 1

    def test_old_event_of_unknown_kind_stands_out_only_when_everyone_knew(self, tmp_path: Path) -> None:
        """終わりの記憶に残っていない出来事は、全員が知ったものだけが目立つ出来事に入り、起きた時刻の巡りに ★ が付く。"""
        run = record_run(tmp_path / "r", dict.fromkeys("abc", CHOOSING), {})
        for name, events in {
            "a": ["鐘が鳴った。", "門が開いた。"],
            "b": ["鐘が鳴った。", "門が開いた。"],
            "c": ["鐘が鳴った。"],
        }.items():
            change_call(run, name, being_id=name, character_name=name, prompt=_prompt(*events), world_tick=4)
        now = {
            "messages": [{"role": "user", "content": "現在時刻: 1 日目"}],
            "system_prompt_id": None,
            "toolset_id": None,
        }
        first = json.loads(_lines(run / "prompt_dataset" / "calls.jsonl")[0])
        rows = [json.loads(line) for line in _lines(run / "prompt_dataset" / "calls.jsonl")]
        rewrite_rows(
            run / "prompt_dataset" / "calls.jsonl",
            [{**first, "llm_call_id": "z", "prompt": now, "world_tick": 1}, *rows],
        )

        outstanding, _, others = (
            _page(run).text.partition("全員が知ったものだけを並べた。")[2].partition("ほかの出来事")
        )

        assert outstanding.startswith("2 巡り目[1 日目] 鐘が鳴った。3 / 3 人") and "門が開いた。" not in outstanding
        assert "門が開いた。" in others

    def test_unreadable_memory_is_said_to_be_missing(self, tmp_path: Path) -> None:
        """終わりの記憶が無いか形の違う run では、知らせの種類が出ていないことを、記録の欠けに書く。"""
        run = record_run(tmp_path / "r", {"a": CHOOSING}, {})
        _keep_states(run / "beings.sqlite", "being_state", [("short_term_memory", {"being_id": "a"})])

        assert "r: 終わりの記憶を読めない" in _page(run).text

    def test_memory_with_one_unknown_experience_is_said_to_be_unreadable(self, tmp_path: Path) -> None:
        """終わりの記憶に、知らない形の経験が 1 つでもあれば、読めた分だけを黙って出さず、読めないと書く。考えの途切れ (lapse) は知っている形。"""
        known = [{"attempt": {}}, _noticed("山が崩れた。", route=EnvironmentNotice(), wakes=True), {"lapse": {}}]
        readable, changed = (record_run(tmp_path / name, {"a": CHOOSING}, {}) for name in ("readable", "changed"))
        _keep_memory(readable, "a", known)
        _keep_memory(changed, "a", [*known, {"a_kind_of_a_later_version": {}}])

        assert "山が崩れた。" in _page(readable).text and "終わりの記憶を読めない" not in _page(readable).text
        assert "changed: 終わりの記憶を読めない" in _page(changed).text

    def test_people_end_in_words_that_fit_every_scenario(self, tmp_path: Path) -> None:
        """人の終わりは、死亡、生きて終わった、決着なしのどれかで出て、死んだ巡りに † が付く。結末の文はシナリオの写しから取り、無ければ中だけの名前と断って出す。"""
        names = {"a": "アン", "b": "ベン", "c": "シア", "d": "ダン"}
        run = record_run(
            tmp_path / "r", dict.fromkeys(names, CHOOSING), {}, conditions={"scenario_path": "data/scenarios/s.yaml"}
        )
        for being_id, name in names.items():
            change_call(run, being_id, being_id=being_id, character_name=name)
        (run / "s.yaml").write_text(
            'outcomes:\n  won: { announcement: "{each_person}は門を出た。" }\n', encoding="utf-8"
        )
        ends = {"a": {"outcome_id": "won"}, "b": {"died": {}}, "c": {"undecided": {}}, "d": {"outcome_id": "lost"}}
        outcomes = [{"person": person, "outcome": outcome} for person, outcome in ends.items()]
        states: list[tuple[str, dict[str, Any]]] = [
            ("person_outcomes", {"world_id": "w", "outcomes": outcomes}),
            ("person_vitals", {"person": "a", "life_state": {"alive": {}}}),
            ("person_vitals", {"person": "b", "life_state": {"dead": {"died_at": 1}}, "a_field_of_a_later_version": 1}),
        ]
        _keep_states(run / "world.sqlite", "world_state", states)

        text = _page(run).text

        flow = text.partition("出来事の流れ")[2].partition("詳しい数字")[0]
        assert "2†" in flow and "終生きて終わった死亡決着なし生きて終わった" in flow and "lost" not in flow
        assert "アン 1 手、終わり: 生きて終わったアンは門を出た。" in text
        assert "記録に無い (シナリオの中だけの名前: lost)" in text


class TestOccurrencesOfOneOrigin:
    """観測の記録 (observations.jsonl) がある run で、1 つの出来事が 1 度だけ、run の前半でも並ぶことを保証する。"""

    def _listed(self, tmp_path: Path, *rows: dict[str, Any], **calls: dict[str, Any]) -> tuple[str, str]:
        run = record_run(tmp_path / "r", dict.fromkeys("abcd", CHOOSING), {}, observations=rows)
        for name in "abcd":
            change_call(run, name, being_id=name, character_name=name, **calls.get(name, {}))
        outstanding, _, others = _page(run).text.partition("1 つにまとめた。")[2].partition("ほかの出来事")
        return outstanding, others.partition("転機")[0]

    def test_different_words_for_one_occurrence_become_one_event(self, tmp_path: Path) -> None:
        """同じ出来事を「あなたが」「アンが」と人ごとに違う文で知った 3 人は 1 件にまとまり、多くの人に届いた文が見出しになり、人ごとの文は開くと出る。最初に知った手も全員の文から探す。"""
        said = "アンが鐘を鳴らした。"
        outstanding, _ = self._listed(
            tmp_path,
            told(2, {"a": "あなたが鐘を鳴らした。", "b": said, "c": said}),
            c={"prompt": _prompt(said), "world_tick": 3},
        )

        assert outstanding.startswith(
            "3 巡り目[1 日目] アンが鐘を鳴らした。3 / 4 人、知って最初の手: 4 巡り目 c人ごとの文: 2 通り"
            "a[1 日目] あなたが鐘を鳴らした。b、c[1 日目] アンが鐘を鳴らした。"
        )
        assert outstanding.count("巡り目[") == 1

    def test_same_words_from_two_occurrences_stay_two_events(self, tmp_path: Path) -> None:
        """同じ巡りに同じ文が届いても、元の出来事が違えば 2 件並ぶ。"""
        outstanding, _ = self._listed(tmp_path, *[told(0, {"a": "鐘が鳴った。"})] * 2)

        assert outstanding.count("鐘が鳴った。") == 2

    def test_two_texts_told_to_one_person_are_two_events(self, tmp_path: Path) -> None:
        """1 つの行為から同じ人に 2 つの文が届いたら、別のことを伝えているので、まとめずに 2 件並べる。"""
        row = told(0, {"a": "鐘が鳴った。", "b": "鐘が鳴った。"})
        row["observations"] += told(0, {"a": "門が開いた。", "b": "門が開いた。"})["observations"]

        outstanding, _ = self._listed(tmp_path, row)

        assert "鐘が鳴った。2 / 4 人" in outstanding and "門が開いた。2 / 4 人" in outstanding
        assert "人ごとの文" not in outstanding

    def test_headline_is_what_was_seen_rather_than_only_heard(self, tmp_path: Path) -> None:
        """音だけで知った人の方が多くても、見出しは見た人の文になる。"""
        row = told(0, dict.fromkeys("abc", "どこかで物音がした。"), sense="SOUND", route="seen_or_heard")
        row["observations"] += told(0, {"d": "岩が崩れた。"}, sense="SIGHT", route="seen_or_heard")["observations"]

        outstanding, _ = self._listed(tmp_path, row)

        assert outstanding.startswith("1 巡り目[1 日目] 岩が崩れた。4 / 4 人")

    def test_headline_names_the_person_when_as_many_people_read_you(self, tmp_path: Path) -> None:
        """「あなたが」で知った人と名前で知った人が同じ数なら、誰のことか分かる名前の文が見出しになる。"""
        outstanding, _ = self._listed(
            tmp_path, told(0, {"a": "あなたが鐘を鳴らした。", "b": "アンが鐘を鳴らした。"}, named_you="a")
        )

        assert outstanding.startswith("1 巡り目[1 日目] アンが鐘を鳴らした。2 / 4 人")

    def test_you_written_on_a_sign_does_not_move_the_headline(self, tmp_path: Path) -> None:
        """「あなた」の字が入っていても、読む人を指していない文 (看板の文など) は、見出しを選ぶときに避けない。"""
        sign = "鐘が鳴り、「あなたの番だ」と書かれた札が下りた。"
        outstanding, _ = self._listed(tmp_path, told(0, {"b": "あなたの頭上で鐘が鳴った。", "a": sign}, named_you="b"))

        assert outstanding.startswith(f"1 巡り目[1 日目] {sign}2 / 4 人")

    def test_what_people_were_told_of_their_own_action_is_not_an_event(self, tmp_path: Path) -> None:
        """自分の行為について本人に届いた文は、目立つとされていても出来事に入れない。流れの表にその人の手として出ているため。"""
        outstanding, others = self._listed(
            tmp_path, told(0, dict.fromkeys("ab", "広場に着いた。"), route="own_action", wants_wake=False)
        )

        assert "広場に着いた。" not in outstanding + others

    def test_notable_sound_stands_out_but_what_people_did_does_not(self, tmp_path: Path) -> None:
        """目立つとされた遠吠えは、音で届いても目立つ出来事に入る。目立つとされても、人の動作を見たこと、歩いて着いたことは入らない。目立たないとされた出来事は、半分以上の人が知ればほかの出来事に入る。"""
        seen: dict[str, Any] = {"route": "seen_or_heard", "wants_wake": False}
        two = ("a", "b")
        outstanding, others = self._listed(
            tmp_path,
            told(0, {"a": "獣が吠えた。"}, sense="SOUND", **seen),
            told(0, dict.fromkeys(two, "ベンが棚を探った。"), action_kind="EXPLORE", sense="SIGHT", **seen),
            told(0, dict.fromkeys(two, "ベンが来た。"), sense="SIGHT", kind="PERSON_WALKED_IN", **seen),
            told(0, dict.fromkeys(two, "風が吹いた。"), sense="SOUND", stands_out=False, **seen),
        )

        assert "獣が吠えた。" in outstanding
        for quiet in ("ベンが棚を探った。", "ベンが来た。", "風が吹いた。"):
            assert quiet not in outstanding and quiet in others

    @pytest.mark.parametrize("action_kind", ["SPEAK", "INTRODUCE_SELF"])
    def test_only_speech_is_left_out_even_when_a_speech_is_one_letter(self, tmp_path: Path, action_kind: str) -> None:
        """「門」とだけ言った人がいても、その字を含む出来事は消えない。発言として届いた観測だけが除かれる。"""
        outstanding, others = self._listed(
            tmp_path,
            told(0, dict.fromkeys("ab", "門が開いた。")),
            told(0, dict.fromkeys("ab", "アンが「門」と言った。"), action_kind=action_kind, route="seen_or_heard"),
            a={"output": _speaking("門")},
        )

        assert "門が開いた。" in outstanding
        assert "と言った。" not in outstanding + others

    def test_run_without_the_record_says_why_nothing_is_put_together(self, tmp_path: Path) -> None:
        """観測の記録が無い run では、人ごとに文が違う出来事をまとめていないことと、その理由を書く。記録がある run では書かない。"""
        why = "どの文が同じ出来事から出たかの記録が無い run なので"

        assert why in _page(record_run(tmp_path / "old", {"a": CHOOSING}, {})).text
        assert why not in _page(record_run(tmp_path / "new", {"a": CHOOSING}, {}, observations=[told(0, {})])).text


def _decided(person: str, outcome: str, world_tick: int, occurrence: int) -> dict[str, Any]:
    return {"person": person, "outcome_id": outcome, "world_tick": world_tick, "occurrence": occurrence}


class TestWhoLeftBeforeTheEnd:
    """世界が終わったときに一緒に結末が決まった人と、その前に離れた人が、シナリオの言葉に頼らず分かれることを保証する。"""

    def _flow(self, tmp_path: Path, ending: dict[str, Any], **outcomes: str) -> str:
        run = record_run(tmp_path / "r", dict.fromkeys(outcomes, CHOOSING), {}, ending=ending)
        for name in outcomes:
            change_call(run, name, being_id=name, character_name=name)
        decided = [{"person": person, "outcome": {"outcome_id": outcome}} for person, outcome in outcomes.items()]
        _keep_states(run / "world.sqlite", "world_state", [("person_outcomes", {"world_id": "w", "outcomes": decided})])
        return _page(run).text.partition("空いた所は手番が無かった。")[2].partition("目立つ出来事")[0]

    def test_who_was_out_before_the_last_outcome_left_early(self, tmp_path: Path) -> None:
        """5 巡り目に世界が終わったとき、2 巡り目に結末が決まった人と、同じ 5 巡り目でも先に別の出来事で決まった人は「途中で世界を離れた」、最後の出来事で決まった人は、勝ちでも負けでも「生きて終わった」。決まった巡りに ◆ が付く。"""
        rows = [_decided("a", "out", 1, 0), _decided("b", "out", 4, 1), _decided("c", "won", 4, 2)]
        rows += [_decided("d", "lost", 4, 2)]

        flow = self._flow(
            tmp_path,
            {"outcome": "WORLD_ENDED", "last_tick": 4, "outcomes_decided": rows},
            a="out",
            b="out",
            c="won",
            d="lost",
        )

        assert flow.endswith(
            "2◆5◆◆◆終途中で世界を離れた (2 巡り目)途中で世界を離れた (5 巡り目)"
            "生きて終わった (5 巡り目)生きて終わった (5 巡り目)"
        )

    def test_occurrences_of_a_resumed_run_are_not_taken_for_those_before(self) -> None:
        """再開した run の出来事の番号は 0 から付き直すので、前の run の同じ番号の出来事で決まった人を、一緒に終わった人とみない。"""
        ends = {
            person: EndOfPerson(fate=Fate.REACHED_AN_OUTCOME_ALIVE, outcome_id="won", died_in_round=None)
            for person in "ab"
        }
        before = {"outcome": "INTERRUPTED", "last_tick": 4, "outcomes_decided": [_decided("a", "won", 4, 0)]}
        after = {"outcome": "WORLD_ENDED", "last_tick": 4, "outcomes_decided": [_decided("b", "won", 4, 0)]}

        told_ends = with_who_left_early(ends, [before, after], {})

        assert {person: end.fate for person, end in told_ends.items()} == {
            "a": Fate.LEFT_BEFORE_THE_END,
            "b": Fate.REACHED_AN_OUTCOME_ALIVE,
        }

    def test_who_reached_an_outcome_while_the_world_went_on_left_early(self, tmp_path: Path) -> None:
        """世界が終わらず巡りの上限で止まった run では、結末になった人は、最後の巡りに決まっていても途中で離れた人になる。"""
        rows = [_decided("a", "out", 4, 0)]

        flow = self._flow(
            tmp_path, {"outcome": "ROUND_LIMIT_REACHED", "last_tick": 4, "outcomes_decided": rows}, a="out"
        )

        assert flow.endswith("途中で世界を離れた (5 巡り目)")

    def test_old_run_takes_the_last_thing_the_person_knew(self, tmp_path: Path) -> None:
        """結末の決まった巡りの記録が無い run では、最後に何かが届いた巡りを離れた巡りとみる。"""
        for name, last_known in {"a": 2, "b": 5}.items():
            (tmp_path / name).mkdir()
            run = record_run(
                tmp_path / name / "r", {name: CHOOSING}, {}, ending={"outcome": "WORLD_ENDED", "last_tick": 4}
            )
            change_call(run, name, being_id=name, character_name=name)
            _keep_memory(
                run, name, [_noticed("終わった。", route=EnvironmentNotice(), wakes=True, world_round=last_known)]
            )
            outcome = {"world_id": "w", "outcomes": [{"person": name, "outcome": {"outcome_id": "out"}}]}
            _keep_states(run / "world.sqlite", "world_state", [("person_outcomes", outcome)])

        assert "終途中で世界を離れた (2 巡り目)" in _page(tmp_path / "a" / "r").text
        assert "終生きて終わった (5 巡り目)" in _page(tmp_path / "b" / "r").text


class TestTheNumbers:
    """数字が分母つきで正しく、記録の無い数を 0 と見せないことを保証する。"""

    def test_run_without_results_says_so_instead_of_zero(self, tmp_path: Path) -> None:
        """結果の記録が無い run では、行えた手、断られた手、失敗の欄に「この run には記録が無い」と出る。"""
        text = _page(record_run(tmp_path / "r", {"a": CHOOSING}, {})).text

        assert "行えた手この run には記録が無い" in text
        assert "断られた手と選び間違いこの run には記録が無い" in text
        assert "失敗この run には記録が無い" in text
        assert "どうなったかの記録がある手: 0 / 1 手" in text

    def test_failures_are_grouped_by_the_text_shown_and_lead_back_to_the_hands(self, tmp_path: Path) -> None:
        """同じ文で断られた手は 1 つにまとまり、数、くり返した人、元の手への印が付き、次の手で行えた割合も出る。"""
        refused = {**result("REFUSED", "PRECONDITION"), "noticed": "鍵が掛かっている。"}
        results = {"a": refused, "b": refused, "c": result(), "d": {**result("MISFIT"), "noticed": "その扉は無い。"}}
        run = record_run(tmp_path / "r", dict.fromkeys(results, CHOOSING), results)

        page = _page(run)

        failures = page.text.partition("失敗断られた手")[2].partition("効率")[0]
        assert "断られた手と選び間違い: 3 / 4 手 (75%)" in page.text
        assert "断られた次の手で行えた: 1 / 2 手 (50%)" in failures
        assert "× 断られた (PRECONDITION) 2 / 4 手鍵が掛かっている。同じ文を 2 回以上: エイダ 2 回" in failures
        assert "× 選び間違い 1 / 4 手その扉は無い。" in failures
        assert page.links.count("te1") == 2

    def test_cost_is_shared_out_and_unknown_cost_is_counted(self, tmp_path: Path) -> None:
        """費用は、行えなかった手の分と書き起こしの分を全体に対して出し、費用の分からない呼び出しの数も書く。"""
        run = record_run(
            tmp_path / "r",
            {"a": CHOOSING, "b": CHOOSING, "w": WRITING, "x": WRITING},
            {"a": result(), "b": result("REFUSED", "BUSY")},
            metrics={"a": {"cost_usd": 0.05}, "b": {"cost_usd": 0.03}, "w": {"cost_usd": 0.02}},
        )

        text = _page(run).text

        assert "費用0.100 ドル (4 回、うち 1 回は記録なし)" in text
        assert "世界で行えなかった手の費用0.030 / 0.100 ドル (30%)" in text
        assert "エピソードを書く2 / 4 回 (50%)0.020 / 0.100 ドル (20%)" in text

    def test_tokens_the_provider_did_not_return_are_not_counted_as_zero(self, tmp_path: Path) -> None:
        """キャッシュの割合は、接続先の返事に、入力と当たった分の両方の数がある呼び出しだけで出し、その呼び出しの数を添える。当たらなかった (0) 呼び出しは数に入り、metrics に 0 とあっても返事に数の無い呼び出しは入らない。どの返事にも数が無ければ、記録なしと出す。"""
        run = record_run(
            tmp_path / "r", dict.fromkeys("abc", CHOOSING), {}, metrics={"c": {"prompt_tokens": 0, "cached_tokens": 0}}
        )
        hit = {"prompt_tokens": 1000, "prompt_tokens_details": {"cached_tokens": 600}}
        missed = {"prompt_tokens": 1000, "prompt_tokens_details": {"cached_tokens": 0}}
        for name, usage in {"a": hit, "b": missed, "c": {"prompt_tokens": 5000}}.items():
            change_call(run, name, response={"raw": {"usage": usage}})

        text = _page(run).text

        assert "キャッシュに当たった入力600 / 2,000 トークン (30%)、数の記録がある 2 / 3 回の合計" in text
        assert "出力のうち考えた分記録なし (0 / 3 回)" in text

    @pytest.mark.parametrize("has_results", [True, False])
    def test_call_sent_again_is_not_a_hand(self, tmp_path: Path, has_results: bool) -> None:
        """途中で切れて送り直した呼び出しは、手の数と「次の手」に入らず、費用と「道具を選ばずに終わった呼び出し」に入る。知ったことは送り直した方の手に出る。結果の記録が無い run でも同じ数になる。"""
        refused = {**result("REFUSED", "PRECONDITION"), "noticed": "鍵が掛かっている。"}
        results = {"a": refused, "b": result("CUT_OFF_AND_RESENT"), "c": result()} if has_results else {}
        costs = {name: {"cost_usd": 0.01} for name in "abc"}
        run = record_run(tmp_path / "r", dict.fromkeys("abc", CHOOSING), results, metrics=costs)
        change_call(run, "b", output={}, world_tick=1, prompt=_prompt("鐘が鳴った。"))
        change_call(run, "c", world_tick=1, prompt=_prompt("鐘が鳴った。"))

        page = _page(run)

        assert "手の数2 手 (1 人)" in page.text and "費用0.030 ドル (3 回)" in page.text
        assert "道具を選ばずに終わった呼び出し1 / 3 回 (33%)" in page.text
        assert "この手の前に知ったこと- [1 日目] 鐘が鳴った。" in page.text
        assert [name for name in page.ids if name.startswith("te") and name != "te"] == ["te1", "te2"]
        if has_results:
            assert "断られた次の手で行えた: 1 / 1 手 (100%)" in page.text
            assert "世界で行えなかった手の費用0.020 / 0.030 ドル (67%)" in page.text

    def test_run_that_stopped_on_an_error_says_so(self, tmp_path: Path) -> None:
        """例外で止まった run は、途中で落ちたことと、記録に残った例外の文が概要に出る。数えずに終わった数を 0 件とは書かない。"""
        ending = {"outcome": "ERROR", "error": "Boom()", "llm_calls_not_recorded": None}
        run = record_run(tmp_path / "r", {"a": CHOOSING}, {}, ending=ending)

        text = _page(run).text

        assert "途中で落ちた: Boom()" in text
        assert "書けなかった呼び出しrun の終わりに数えていない" in text


class TestWhatWasLost:
    """書き起こしの費用を書けなかったことと、いきさつ無しで忘れたことが、画面で 0 と「記録なし」を混ぜずに読めることを保証する。"""

    def test_forgotten_ranges_say_who_and_how_far(self, tmp_path: Path) -> None:
        """忘れた範囲は、人の名前、忘れた巡り、どの巡りまでの出来事かが 1 から数えて出る。いきさつがあとから書けた範囲は、忘れた回数に入れず、別に数える。書けなかった費用は件数で出る。"""
        ranges = [forgotten(0, 3), forgotten(None, 4), forgotten(2, 5, came_later=True)]
        ending = {"forgotten_without_backstory": ranges, "aux_llm_calls_not_recorded": 2}
        text = _page(record_run(tmp_path / "r", {"a": CHOOSING}, {"a": result()}, ending=ending)).text

        assert "いきさつ無しで古い出来事を忘れたこと: 2 回 (ほかに、いきさつがあとから書けたもの 1 回)" in text
        assert "エイダ4 巡り目に、1 巡り目までの出来事 3 件を忘れた" in text
        assert "エイダ5 巡り目に、出来事 3 件を忘れた (どの巡りまでかは記録なし)" in text
        assert "エイダ6 巡り目に、3 巡り目までの出来事 3 件を忘れた。いきさつは、忘れたあとに書けた" in text
        assert "書けなかった書き起こしの費用2 件" in text

    def test_nothing_lost_and_not_counted_are_told_apart(self, tmp_path: Path) -> None:
        """数えて 0 だった run は 0 と出る。欄の無い前の run と、つなげた run の片方にだけ欄がある run は、数えていないと出る。"""
        none = {"forgotten_without_backstory": [], "aux_llm_calls_not_recorded": 0}
        counted = _page(record_run(tmp_path / "counted", {"a": CHOOSING}, {}, ending=none)).text
        before = _page(record_run(tmp_path / "before", {"a": CHOOSING}, {})).text
        joined = {**none, "resumed_from": "/gone/before"}
        resumed = _page(record_run(tmp_path / "resumed", {"b": CHOOSING}, {}, ending=joined)).text

        assert "いきさつ無しで古い出来事を忘れたこと: 0 回" in counted
        assert "書けなかった書き起こしの費用0 件" in counted
        for text in (before, resumed):
            assert "いきさつ無しで古い出来事を忘れたかは、run の終わりに数えていない" in text
            assert "書けなかった書き起こしの費用run の終わりに数えていない" in text


class TestRunsReadTogether:
    """止めて再開した run と、比べる run の扱いを保証する。"""

    def test_resumed_run_is_counted_with_the_run_it_continues(self, tmp_path: Path) -> None:
        """再開した run は、隣にある元の run とつなげて数え、つなげたことを書く。"""
        record_run(tmp_path / "first", {"a": CHOOSING}, {"a": result()})
        second = record_run(
            tmp_path / "second", {"b": CHOOSING}, {"b": result()}, ending={"resumed_from": "/gone/var/runs/first"}
        )

        text = _page(second).text

        assert "手の数2 手 (1 人)" in text and "つなげて数えた: first → second" in text

    def test_missing_earlier_run_is_named(self, tmp_path: Path) -> None:
        """再開した run の元の run が手元に無ければ、その名前を挙げ、その分が入っていないと書く。"""
        run = record_run(tmp_path / "r", {"a": CHOOSING}, {}, ending={"resumed_from": "/gone/first"})

        assert "続きの元の run (first) が手元に無く" in _page(run).text

    def test_run_that_continues_a_run_of_its_own_name_ends(self, tmp_path: Path) -> None:
        """続きの元の run の名前が自分と同じでも画面はでき、元の run が手元に無いと書く。"""
        run = record_run(tmp_path / "r", {"a": CHOOSING}, {}, ending={"resumed_from": "/gone/r"})

        text = _page(run).text

        assert "続きの元の run (r) が手元に無く" in text and "手の数1 手" in text

    def test_hands_before_the_record_starts_are_said_to_be_absent(self, tmp_path: Path) -> None:
        """続きの元が分からないまま途中の巡りから始まる記録では、それまでの手が入っていないと書く。"""
        run = record_run(tmp_path / "r", {"a": CHOOSING}, {})
        change_call(run, "a", world_tick=4)

        assert "4 巡り目までの手は、この記録に入っていない" in _page(run).text

    def test_comparison_names_the_conditions_that_differ_first(self, tmp_path: Path) -> None:
        """比べる run を渡すと、条件の違う所を先に挙げ、両方の数を並べる。"""
        ours = record_run(tmp_path / "ours", {"a": CHOOSING}, {}, conditions={"profile": "p", "max_world_ticks": 3})
        theirs = record_run(tmp_path / "theirs", dict.fromkeys("ab", CHOOSING), {}, conditions={"profile": "p"})

        text = _page(ours, "--compare-with", str(theirs)).text

        assert "条件が違う: 巡りの上限。" in text
        assert "手の数1 手 (1 人)2 手 (1 人)" in text

    def test_run_of_the_old_world_is_refused(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """古い世界の run では画面を作らず、理由を出して失敗で終わる。"""
        run = record_run(tmp_path / "r", {"a": CHOOSING}, {}, world="world_graph")

        assert main([str(run)]) == 2

        assert not (run / "analysis.html").exists()
        assert "新しい世界の run の記録ではない" in capsys.readouterr().err
