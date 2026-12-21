"""会議の始まりと終わりの理由の語彙が、enum の 1 か所だけで宣言されていることを保証する。"""

from __future__ import annotations

from ai_rpg_world.domain.world_graph.enum.meeting_trigger import (
    MeetingEndReason,
    MeetingStartTrigger,
)


class TestTheVocabularyIsDeclaredOnce:
    """理由の語彙が 1 か所で宣言されている。"""

    def test_the_producers_use_the_enum_values(self) -> None:
        """生産側が enum の値を使っている。

        `game_phase_store` が生の文字列リテラルを書くと、語彙が
        2 か所に分かれて網羅テストが意味を失う (表には無いが実際に飛ぶ理由が
        生まれる)。**ソースを読んで、生リテラルが残っていないことを見る。**
        """
        from pathlib import Path

        root = Path(__file__).resolve().parents[3] / "src" / "ai_rpg_world"
        producers = (root / "application" / "world_graph" / "game_phase_store.py",)
        vocabulary = {t.value for t in MeetingStartTrigger} | {r.value for r in MeetingEndReason}
        offenders = []
        for path in producers:
            text = path.read_text(encoding="utf-8")
            for word in vocabulary:
                if f'"{word}"' in text:
                    offenders.append(f'{path.name}: "{word}"')

        assert offenders == [], f"生産側に理由の生リテラルが残っています。enum の .value を使ってください: {offenders}"

    def test_the_two_vocabularies_do_not_overlap(self) -> None:
        """始まりの理由と終わりの理由が重なっていない。

        重なると、どちらの表を引くべきかが理由だけでは決まらない。
        """
        start = {t.value for t in MeetingStartTrigger}
        end = {r.value for r in MeetingEndReason}

        assert start & end == set(), start & end
