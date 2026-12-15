from __future__ import annotations

import json

import pytest

from ai_rpg_world.being.contract import PersonInText, ReaderInText, TextWithPeople, UnidentifiedPerson
from ai_rpg_world.being.contract_json.text_json import text_from_json, text_to_json
from ai_rpg_world.persistence.stored_memento_exception import StoredMementoUnreadableException


class TestTextJson:
    """人のプレースホルダーを持つ文の JSON が、当てた人の種類を落とさず、読む本人の種類が無いころの保存も読めることを保証する。"""

    def test_every_kind_of_person_survives_a_round_trip(self) -> None:
        """だれか分かる人・読む本人・見分けられない人を当てた文を JSON の文字にして読み戻すと、元と等しい (#2584)。"""
        text = TextWithPeople(
            template="{actor}が{target}を呼び、{someone}が見ていた。",
            people={
                "actor": PersonInText(handle=2, appearance="小柄な女", visible_name="サヨ"),
                "target": ReaderInText(),
                "someone": UnidentifiedPerson(),
            },
        )

        assert text_from_json(json.loads(json.dumps(text_to_json(text)))) == text

    def test_text_saved_before_the_reader_was_a_kind_keeps_the_name(self) -> None:
        """読む本人の種類が無いころに保存した文は、本人も名前のまま PersonInText として読む (#2584)。"""
        saved = {
            "template": "{actor}が{target}を呼んだ。",
            "people": {"actor": None, "target": {"handle": 0, "appearance": "背の高い男", "visible_name": "ジン"}},
        }

        assert text_from_json(saved) == TextWithPeople(
            template="{actor}が{target}を呼んだ。",
            people={
                "actor": UnidentifiedPerson(),
                "target": PersonInText(handle=0, appearance="背の高い男", visible_name="ジン"),
            },
        )

    def test_reader_saved_with_anything_inside_is_refused(self) -> None:
        """読む本人の印の中に知らない欄があれば、読み捨てずに StoredMementoUnreadableException を投げる。"""
        with pytest.raises(StoredMementoUnreadableException):
            text_from_json({"template": "{actor}が来た。", "people": {"actor": {"reader": {"handle": 1}}}})
