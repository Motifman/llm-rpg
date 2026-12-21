"""scripts/build_run_analysis.py が、run の記録だけから、数字と表の入った 1 枚の HTML を作ることを保証する。"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from scripts.build_run_analysis import main
from scripts.run_scenario_experiment import main as run_experiment

from tests.support.recorded_run_files import CHOOSING, WRITING, change_call, record_run, result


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
        assert "手の数4 手 (4 人)" in page.text
        assert "行えた手4 / 4 手 (100%)" in page.text
        assert "巡りの上限まで回った" in page.text
        assert page.text.count("終わり: 決着なし") == 4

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

        listed = _page(run).text.partition("左は、それを知って最初に選んだ手。")[2].partition("転機")[0]

        assert listed == "1 巡り目 a[1 日目] 門が開いた。 2 / 4 人"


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

    def test_run_that_stopped_on_an_error_says_so(self, tmp_path: Path) -> None:
        """例外で止まった run は、途中で落ちたことと、記録に残った例外の文が概要に出る。数えずに終わった数を 0 件とは書かない。"""
        ending = {"outcome": "ERROR", "error": "Boom()", "llm_calls_not_recorded": None}
        run = record_run(tmp_path / "r", {"a": CHOOSING}, {}, ending=ending)

        text = _page(run).text

        assert "途中で落ちた: Boom()" in text
        assert "書けなかった呼び出しrun の終わりに数えていない" in text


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
