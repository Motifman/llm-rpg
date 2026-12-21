"""会議と投票の決まりが、engine の実装から書き起こされて全員に伝わる。

## 写した規則は、実装とずれる

station_drill は決まりを ``llm_public_intro`` に手で写していた。

    投票は最多票の 1 人が追放される。同数なら誰も追放されない。
    棄権も 1 票として数える。

素直に読めば「1 票入った人が追放される」。**実装はそう動かない。**
``resolve_vote`` は最多票が棄権の数を **上回る** ことを求める。

実 run 011 はこうなった。クゼ 1 票・棄権 2 票 → **誰も追放されなかった**。
モリはインポスターを正しく当てていた。

    クゼが死体を二つも見つけたと言いながら棚卸しは進んでいない。

ハギの独白が、そのまま欠落の証拠になっている。

    確証がないまま名指しはできない。棄権だ。

**自分の棄権が犯人を守ることを知らないまま棄権した。** 文から導けない以上、
これは推理力の問題ではない。

## 人数も写されていた

インポスターのペルソナに「他の 3 人はクルーで」とあった。実際は 4 人。
#949 でルール節はデータから生成するようにしたが、ペルソナの本文は手書きの
まま残り、**同じプロンプトの中で矛盾していた**。#938 で人を 1 人増やした
ときの置き去りが 5 箇所目。
"""

from __future__ import annotations

import json
from pathlib import Path

from ai_rpg_world.application.llm.services.world_briefing import (
    build_meeting_rules_text,
)
from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.domain.world_graph.service.vote_tally import resolve_vote

_SCENARIOS = Path(__file__).resolve().parents[2] / "data" / "scenarios"
_DRILL = _SCENARIOS / "station_drill.json"
_ABSTENTION_COST = "棄権が誰も追放しない結果につながれば、襲う者には次に襲える機会が残る"


class TestTheVotingRulesReachEveryone:
    """投票の決まりが、全員のシステムプロンプトに載る。"""

    def test_abstention_is_explained_as_a_choice_with_a_consequence(self) -> None:
        """棄権で追放を止めると、襲う者に次の機会が残ると説明する。

        run 016 / 017 のクルーは、棄権を「確信がないときに何もしない」
        選択として扱い、誰も追放しない場合の代償を判断理由に載せなかった。
        投票先を指示せず、棄権が生む結果だけを集計規則の隣で伝える。
        """
        text = build_meeting_rules_text(meeting_enabled=True)

        assert _ABSTENTION_COST in text

    def test_the_words_match_what_the_tally_actually_does(self) -> None:
        """書いてある帰結が、集計の実装と一致する。

        **文だけを見るテストは、実装が変わった日に嘘を守る。** run 011 の
        再現 (1 票対棄権 2 票) を実際に集計して、誰も追放されないことを
        確かめる。ここが崩れたら文も直す必要がある。
        """
        mori, hagi, kuze = PlayerId(1), PlayerId(5), PlayerId(3)
        ballots = {mori: kuze, hagi: None, kuze: None}

        result = resolve_vote(ballots)

        assert result.counts == {kuze: 1}
        assert result.skip_count == 2
        assert result.ejected_player_id is None

    def test_a_clear_majority_still_ejects(self) -> None:
        """名指しが棄権を上回れば追放される。

        **「常に追放されない」でも上の 2 件は通る**ので、追放される側を
        必ず一緒に見る。
        """
        a, b, c = (PlayerId(i) for i in (1, 2, 3))

        result = resolve_vote({a: c, b: c})

        assert result.ejected_player_id == c


class TestTheNumbersUseTheWorldsOwnClock:
    """持ち時間が、世界の時計と同じ単位で出る。"""

    def test_a_world_without_a_clock_counts_turns_instead(self) -> None:
        """分に直せない世界では「手番 N 回ぶん」と書く。

        裸の数だけを置くと、個数にも識別子にも読める (#949 で地図が
        踏んだ形)。
        """
        text = build_meeting_rules_text(meeting_enabled=True, tick_limit=4, minutes_per_tick=None)

        assert "手番 4 回ぶん" in text
        assert "tick" not in text


class TestSilenceWhereTheConceptIsAbsent:
    """その世界に無い決まりは 1 行も出さない。"""

    def test_a_world_without_meetings_gets_no_abstention_consequence(self) -> None:
        """話し合いの無い世界に、棄権の代償だけが漏れ出さない。"""
        text = build_meeting_rules_text(meeting_enabled=False)

        assert _ABSTENTION_COST not in text

    def test_undeclared_limits_get_no_line(self) -> None:
        """宣言していない調整値の行は出ない。

        既定値を勝手に書くと、**その世界に無い決まりを教えることになる**。
        """
        text = build_meeting_rules_text(meeting_enabled=True)

        assert "持ち時間" not in text
        assert "口を開かない" not in text
        assert "次に集まれるまで" not in text
        # 集計の決まりは調整値と無関係なので、必ず出る。
        assert "棄権" in text


class TestTheHandWrittenCopiesAreGone:
    """シナリオに残った写しが、生成した文と並んで矛盾しない。"""

    def test_the_scenario_no_longer_states_the_tally_rule(self) -> None:
        """集計の決まりがシナリオ本文から消えている。

        消し忘れると、生成した正しい文と**並んで食い違う**。読み手は
        どちらを信じてよいか分からない。
        """
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        intro = raw["metadata"]["llm_public_intro"]

        for stale in ("最多票の 1 人が追放される", "話し合いには制限時間がある"):
            assert stale not in intro, stale

    def test_no_persona_writes_down_a_headcount(self) -> None:
        """ペルソナ本文に参加者の人数が書かれていない。

        インポスターのペルソナが「他の 3 人はクルーで」と言い、ルール節が
        「クルー 4 人」と言っていた。**同じプロンプトの中で矛盾していた。**
        人数はデータから数えて 1 か所で書く。
        """
        raw = json.loads(_DRILL.read_text(encoding="utf-8"))
        crew_count = sum(1 for p in raw["players"] if p["initial_state"].get("role") == "crew")

        for player in raw["players"]:
            for value in player.values():
                if not isinstance(value, str):
                    continue
                for wrong in (f"他の {crew_count} 人", f"他の {crew_count - 1} 人"):
                    assert wrong not in value, f"{player['id']}: {wrong}"
