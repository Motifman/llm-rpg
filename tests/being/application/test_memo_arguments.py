from __future__ import annotations

from typing import Any

import pytest

from ai_rpg_world.being.application.memo_arguments import (
    REJECTED_FROM_NOT_NEEDED,
    REJECTED_KNOWN_FROM_NOT_NEEDED,
    REJECTED_LIMIT_REACHED,
    REJECTED_MISSING_EPISODE_FROM,
    REJECTED_MISSING_FROM,
    REJECTED_MISSING_ID,
    REJECTED_MISSING_PROVENANCE,
    REJECTED_MISSING_TEXT,
    REJECTED_NO_SUCH_MEMO,
    REJECTED_NOT_A_LIST,
    REJECTED_NOT_AN_OBJECT,
    REJECTED_UNKNOWN_DO,
    REJECTED_UNKNOWN_EPISODE,
    REJECTED_UNKNOWN_KIND,
    ReadMemoOperations,
    feedback_text,
    read_memo_operations,
    rejection_text,
)
from ai_rpg_world.being.domain.memo_book import (
    MemoAddition,
    MemoCertainty,
    MemoKind,
    MemoProvenance,
    MemoRemoval,
    MemoRevision,
    MemoSource,
)

HEARD_GUESS = MemoProvenance(source=MemoSource.HEARD, certainty=MemoCertainty.GUESS, source_from="門番")


def _read(*items: Any, episode: bool = False, known: bool = False) -> ReadMemoOperations:
    return read_memo_operations({"memo": list(items)}, episode_source_offered=episode, known_source_offered=known)


class TestReadingMemoOperations:
    """read_memo_operations が、引数 memo の操作を 1 件ずつ確かめ、崩れた操作だけを外すことを保証する。"""

    def test_missing_argument_is_not_present(self) -> None:
        """引数 memo が無ければ、操作も外した操作も無く、引数は無かったと返す。"""
        read = read_memo_operations({"inner_thought": "…"}, episode_source_offered=False)

        assert (read.operations, read.rejected, read.present) == ((), (), False)

    def test_null_is_present_but_empty(self) -> None:
        """引数 memo が null なら、引数はあったが操作は無いと返す。"""
        read = read_memo_operations({"memo": None}, episode_source_offered=False)

        assert (read.operations, read.rejected, read.present) == ((), (), True)

    def test_not_a_list_is_rejected_as_a_whole(self) -> None:
        """引数 memo が配列でなければ、位置を持たない 1 件として外す。"""
        read = read_memo_operations({"memo": {"do": "add"}}, episode_source_offered=False)

        assert [(r.index, r.reason) for r in read.rejected] == [(None, REJECTED_NOT_A_LIST)]

    def test_three_operations_are_read_with_their_positions(self) -> None:
        """足す・書き換える・消すを並べると、それぞれの操作を配列の位置と一緒に返す。"""
        read = _read(
            {"do": "add", "kind": "todo", "text": " 事務所で鍵を取る "},
            {"do": "edit", "id": "m_3f2a7b", "text": "鍵を二つ取る"},
            {"do": "remove", "id": "m_91c0de"},
        )

        assert [(r.index, r.do, r.operation) for r in read.operations] == [
            (0, "add", MemoAddition(MemoKind.TODO, "事務所で鍵を取る", None)),
            (1, "edit", MemoRevision("m_3f2a7b", "鍵を二つ取る", None)),
            (2, "remove", MemoRemoval("m_91c0de")),
        ]

    def test_heard_fact_keeps_who(self) -> None:
        """人から聞いた分かったことは、出どころ・確かさ・誰からを持つ。"""
        read = _read(
            {
                "do": "add",
                "kind": "fact",
                "text": "弁は目盛りが関係する",
                "source": "heard",
                "certainty": "guess",
                "from": "門番",
            }
        )

        assert [r.operation for r in read.operations] == [
            MemoAddition(MemoKind.FACT, "弁は目盛りが関係する", HEARD_GUESS)
        ]

    def test_a_broken_operation_does_not_stop_the_others(self) -> None:
        """崩れた操作があっても、その前後の操作は読む。"""
        read = _read({"do": "add", "kind": "todo", "text": "鍵"}, "壊れた", {"do": "remove", "id": "m_3f2a7b"})

        assert [r.index for r in read.operations] == [0, 2]
        assert [(r.index, r.reason, r.raw) for r in read.rejected] == [(1, REJECTED_NOT_AN_OBJECT, "壊れた")]

    @pytest.mark.parametrize(
        ("item", "reason"),
        [
            ({"do": "write", "kind": "todo", "text": "鍵"}, REJECTED_UNKNOWN_DO),
            ({"do": "add", "kind": "plan", "text": "鍵"}, REJECTED_UNKNOWN_KIND),
            ({"do": "add", "kind": "todo", "text": "  "}, REJECTED_MISSING_TEXT),
            ({"do": "edit", "text": "鍵"}, REJECTED_MISSING_ID),
            ({"do": "remove"}, REJECTED_MISSING_ID),
            ({"do": "add", "kind": "fact", "text": "鍵", "source": "self"}, REJECTED_MISSING_PROVENANCE),
            (
                {"do": "add", "kind": "fact", "text": "鍵", "source": "heard", "certainty": "sure"},
                REJECTED_MISSING_FROM,
            ),
            (
                {"do": "add", "kind": "fact", "text": "鍵", "source": "self", "certainty": "sure", "from": "門番"},
                REJECTED_FROM_NOT_NEEDED,
            ),
            (
                {
                    "do": "add",
                    "kind": "fact",
                    "text": "鍵",
                    "source": "episode",
                    "certainty": "sure",
                    "from": "ep_a07c33",
                },
                REJECTED_MISSING_PROVENANCE,
            ),
        ],
        ids=[
            "unknown_do",
            "unknown_kind",
            "blank_text",
            "edit_without_id",
            "remove_without_id",
            "fact_without_certainty",
            "heard_without_from",
            "self_with_from",
            "episode_source_not_offered",
        ],
    )
    def test_broken_operation_is_rejected_with_its_reason(self, item: dict[str, Any], reason: str) -> None:
        """崩れた操作は、崩れ方ごとの理由と元の値を持って外れる。"""
        read = _read(item)

        assert read.operations == ()
        assert [(r.reason, r.raw) for r in read.rejected] == [(reason, item)]

    @pytest.mark.parametrize(
        "provenance",
        [{"source": ["self"], "certainty": "sure"}, {"source": "self", "certainty": {"v": "sure"}}],
        ids=["source_list", "certainty_dict"],
    )
    def test_unhashable_provenance_is_rejected_without_raising(self, provenance: dict[str, Any]) -> None:
        """source や certainty に配列や辞書が入っていても例外を投げず、出どころが崩れた操作として外す。"""
        item = {"do": "add", "kind": "fact", "text": "鍵", **provenance}

        read = _read(item)

        assert [(r.reason, r.raw) for r in read.rejected] == [(REJECTED_MISSING_PROVENANCE, item)]

    @pytest.mark.parametrize("source_from", [123, ["門番"], False], ids=["number", "list", "false"])
    def test_self_with_a_from_that_is_not_text_is_rejected(self, source_from: Any) -> None:
        """自分で確かめたことの from に文字列でない値が書かれていても、書かれているとみなして from を書かないよう外す。"""
        item = {"do": "add", "kind": "fact", "text": "鍵", "source": "self", "certainty": "sure", "from": source_from}

        read = _read(item)

        assert [(r.reason, r.raw) for r in read.rejected] == [(REJECTED_FROM_NOT_NEEDED, item)]

    @pytest.mark.parametrize("source_from", [123, ["門番"]], ids=["number", "list"])
    def test_heard_with_a_from_that_is_not_text_is_rejected(self, source_from: Any) -> None:
        """人から聞いたことの from が文字列でなければ、誰から聞いたかが無いとして外す。"""
        item = {"do": "add", "kind": "fact", "text": "鍵", "source": "heard", "certainty": "sure", "from": source_from}

        read = _read(item)

        assert [r.reason for r in read.rejected] == [REJECTED_MISSING_FROM]

    def test_episode_source_is_read_when_offered(self) -> None:
        """出どころの選択肢にエピソードを出す設定では、エピソードの呼び名を出どころとして読む。"""
        read = _read(
            {
                "do": "add",
                "kind": "fact",
                "text": "籠は 3 人まで",
                "source": "episode",
                "certainty": "sure",
                "from": "ep_a07c33",
            },
            episode=True,
        )

        assert [r.operation for r in read.operations] == [
            MemoAddition(
                MemoKind.FACT,
                "籠は 3 人まで",
                MemoProvenance(source=MemoSource.EPISODE, certainty=MemoCertainty.SURE, source_from="ep_a07c33"),
            )
        ]

    def test_episode_source_without_from_asks_for_the_episode_handle(self) -> None:
        """エピソードから分かったことに from が無ければ、人から聞いたときとは別の理由で外し、文はエピソードの呼び名を求める。"""
        item = {"do": "add", "kind": "fact", "text": "籠は 3 人まで", "source": "episode", "certainty": "sure"}

        read = _read(item, episode=True)

        assert [(r.reason, r.raw) for r in read.rejected] == [(REJECTED_MISSING_EPISODE_FROM, item)]
        assert rejection_text(REJECTED_MISSING_EPISODE_FROM) == (
            "エピソードから分かったこと (episode) には、from にエピソードの呼び名 (ep_ で始まる) を書いてください。"
        )

    def test_episode_source_not_shaped_as_a_handle_is_an_unknown_episode(self) -> None:
        """エピソードから分かったことの from が ep_ で始まらなければ、呼び名を添えずに知らないエピソードとして外す。"""
        item = {
            "do": "add",
            "kind": "fact",
            "text": "籠は 3 人まで",
            "source": "episode",
            "certainty": "sure",
            "from": "ミオ",
        }

        read = _read(item, episode=True)

        assert [r.reason for r in read.rejected] == [REJECTED_UNKNOWN_EPISODE]
        assert rejection_text(REJECTED_UNKNOWN_EPISODE) == "そのエピソードはありません。"

    def test_known_source_is_read_when_offered(self) -> None:
        """出どころに「前から知っていた」を出す設定では、from の無い known を出どころとして読む (#2377)。"""
        read = _read(
            {
                "do": "add",
                "kind": "fact",
                "text": "水門が開くと近道は水に浸かる",
                "source": "known",
                "certainty": "sure",
            },
            known=True,
        )

        assert [r.operation for r in read.operations] == [
            MemoAddition(
                MemoKind.FACT,
                "水門が開くと近道は水に浸かる",
                MemoProvenance(source=MemoSource.KNOWN, certainty=MemoCertainty.SURE),
            )
        ]

    def test_known_source_is_rejected_when_not_offered(self) -> None:
        """出どころに「前から知っていた」を出さない設定 (古い世界) では、known を選ぶと出どころの書き方の誤りとして外す。"""
        read = _read({"do": "add", "kind": "fact", "text": "番号は 1907", "source": "known", "certainty": "sure"})

        assert [r.reason for r in read.rejected] == [REJECTED_MISSING_PROVENANCE]

    def test_known_source_with_a_from_is_rejected_as_known(self) -> None:
        """known に from を書くと、自分で確かめたこととは別の、前から知っていたことには from を書かないという理由で外す。"""
        read = _read(
            {"do": "add", "kind": "fact", "text": "番号は 1907", "source": "known", "certainty": "sure", "from": "父"},
            known=True,
        )

        assert [r.reason for r in read.rejected] == [REJECTED_KNOWN_FROM_NOT_NEEDED]
        assert "前から知っていたこと (known) には from を書きません" in rejection_text(REJECTED_KNOWN_FROM_NOT_NEEDED)


class TestFeedback:
    """外した操作を、本人が直し方の分かる文で返すことを保証する。"""

    def test_limit_names_the_kind_and_its_limit(self) -> None:
        """上限で外れたやることには、分類と件数と直し方を返す。"""
        assert rejection_text(REJECTED_LIMIT_REACHED, kind=MemoKind.TODO) == (
            "やることが上限 (5 件) です。消すか書き換えてください。"
        )

    def test_limit_of_facts_is_twenty(self) -> None:
        """上限で外れた分かったことには、上限の 20 件を返す。"""
        assert rejection_text(REJECTED_LIMIT_REACHED, kind=MemoKind.FACT) == (
            "分かったことが上限 (20 件) です。消すか書き換えてください。"
        )

    def test_unknown_handle_names_the_handle(self) -> None:
        """無い呼び名で外れた操作には、その呼び名を添えて返す。"""
        assert rejection_text(REJECTED_NO_SUCH_MEMO, detail="m_000000") == "m_000000 というメモはありません。"

    def test_feedback_lists_each_rejection_by_position(self) -> None:
        """外した操作を、配列の何件目かと理由の文を 1 行ずつ並べて返す。"""
        text = feedback_text([(0, "text が空です。"), (None, "memo は操作の配列で書いてください。")])

        assert text == (
            "\n\n[メモ] 次の操作は書けませんでした。\n"
            "- 1 件目: text が空です。\n"
            "- memo: memo は操作の配列で書いてください。"
        )

    def test_no_rejection_gives_no_feedback(self) -> None:
        """外した操作も出どころを捨てた操作も無ければ、結果の文に何も足さない。"""
        assert feedback_text([]) == ""

    def test_feedback_tells_which_operations_were_written_without_provenance(self) -> None:
        """出どころを捨てて書いた操作は、書けなかった操作の後ろに、何件目かと「分かったこと (fact) にだけ残る」を添えて返す (#2403)。"""
        text = feedback_text([(0, "text が空です。")], provenance_dropped_indices=[2, 1])

        assert text == (
            "\n\n[メモ] 次の操作は書けませんでした。\n"
            "- 1 件目: text が空です。"
            "\n\n[メモ] 次の操作は書きましたが、出どころは残していません。\n"
            "- 2 件目: source・certainty・from は分かったこと (fact) にだけ残ります。\n"
            "- 3 件目: source・certainty・from は分かったこと (fact) にだけ残ります。"
        )
