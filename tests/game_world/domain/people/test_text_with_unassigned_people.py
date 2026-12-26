from __future__ import annotations

import pytest

from ai_rpg_world.game_world.domain.exception.people_exception import (
    MalformedTemplateException,
    PlaceholderNamesTwoPeopleException,
    PlaceholdersAndPeopleMismatchException,
)
from ai_rpg_world.game_world.domain.people import (
    NoVisibleName,
    PersonHandle,
    PersonRef,
    TextAboutPeople,
    TextWithAssignedPeople,
    TextWithUnassignedPeople,
    Unidentified,
)
from ai_rpg_world.game_world.domain.value_object import DescriptionText, DisplayName, PersonId


def _ref(handle: int) -> PersonRef:
    return PersonRef(handle=PersonHandle(handle), appearance=DescriptionText("旅装の女"), visible_name=NoVisibleName())


class TestTextWithUnassignedPeople:
    """TextWithUnassignedPeople が、作者の書いた人のプレースホルダーのある文を持ち、人を渡されて TextWithAssignedPeople になることを保証する。"""

    def test_placeholders_are_the_named_person_placeholders(self) -> None:
        """placeholders は文のプレースホルダーの名前を、重なりを除いて答える。"""
        text = TextWithUnassignedPeople("{actor}が{target}を起こし、{actor}は去った。")

        assert text.placeholders() == frozenset({"actor", "target"})

    def test_text_without_placeholders_has_no_placeholders(self) -> None:
        """プレースホルダーの無い文の placeholders は空。"""
        assert TextWithUnassignedPeople("扉が軋んだ。").placeholders() == frozenset()

    def test_explains_is_true(self) -> None:
        """プレースホルダーの無い文でも、文があれば失敗を説明できるので、TextWithUnassignedPeople の explains は True を返す。"""
        assert TextWithUnassignedPeople("扉が軋んだ。").explains() is True

    def test_about_each_asks_each_placeholder_with_the_template(self) -> None:
        """about_each はプレースホルダーごとに名前と文そのものを渡して人を問い合わせ、その人を当てはめた TextAboutPeople を返す。"""
        text = TextWithUnassignedPeople("{actor}が{target}を起こした。")
        asked: list[tuple[str, str]] = []

        def person_of(placeholder: str, template: str) -> PersonId:
            asked.append((placeholder, template))
            return PersonId(placeholder)

        about = text.about_each(person_of)

        assert sorted(asked) == [("actor", text.template), ("target", text.template)]
        assert about == text.about({"actor": PersonId("actor"), "target": PersonId("target")})

    def test_placeholders_read_as_collects_what_each_placeholder_reads_as(self) -> None:
        """placeholders_read_as はプレースホルダーごとに名前と文を読み方に渡し、読んだ値を重なりを除いた集合で返す。"""
        text = TextWithUnassignedPeople("{actor}が{target}を起こし、{actor}は去った。")

        read = text.placeholders_read_as(lambda placeholder, template: f"{placeholder}@{template}")

        assert read == frozenset({f"actor@{text.template}", f"target@{text.template}"})

    def test_assign_pairs_each_placeholder_with_a_person(self) -> None:
        """assign にプレースホルダーごとの人を渡すと、同じ文と人を持つ TextWithAssignedPeople になる。"""
        assigned = TextWithUnassignedPeople("{person}は昇降機で外へ出た。").assign({"person": Unidentified()})

        assert assigned == TextWithAssignedPeople(
            template="{person}は昇降機で外へ出た。", people={"person": Unidentified()}
        )

    def test_assign_without_placeholders_takes_no_people(self) -> None:
        """プレースホルダーの無い文は、空の people で assign できる。"""
        assert TextWithUnassignedPeople("扉が軋んだ。").assign({}) == TextWithAssignedPeople(
            template="扉が軋んだ。", people={}
        )

    def test_assign_missing_a_person_raises_domain_exception(self) -> None:
        """プレースホルダーの人が欠けた people で assign すると PlaceholdersAndPeopleMismatchException を投げる。"""
        with pytest.raises(PlaceholdersAndPeopleMismatchException):
            TextWithUnassignedPeople("{actor}が{target}を起こした。").assign({"actor": _ref(1)})

    def test_assign_with_an_extra_person_raises_domain_exception(self) -> None:
        """文に無いプレースホルダーの人を含む people で assign すると PlaceholdersAndPeopleMismatchException を投げる。"""
        with pytest.raises(PlaceholdersAndPeopleMismatchException):
            TextWithUnassignedPeople("{actor}が座った。").assign({"actor": _ref(1), "target": _ref(2)})

    @pytest.mark.parametrize(
        "template",
        ["{}が座った。", "{0}が座った。", "{actor!r}が座った。", "{object.name}を開けた。", "{actor が座った。"],
    )
    def test_malformed_placeholder_is_refused_when_declared(self, template: str) -> None:
        """名前の付いた人のプレースホルダーでない書き方を含む文は、作るときに MalformedTemplateException を投げる。シナリオの読み込みで書き間違いを止めるため。"""
        with pytest.raises(MalformedTemplateException):
            TextWithUnassignedPeople(template)


class TestTextWithUnassignedPeopleNames:
    """TextWithUnassignedPeople が、人ではないプレースホルダーを呼び名で埋め、人のプレースホルダーだけを残すことを保証する。"""

    def test_with_names_fills_the_named_placeholder_and_keeps_people(self) -> None:
        """「{actor}が{origin}からやって来た。」の {origin} を広場で埋めると、{actor} だけが残る。"""
        text = TextWithUnassignedPeople("{actor}が{origin}からやって来た。")

        named = text.with_names({"origin": DisplayName("広場")})

        assert (named.template, named.placeholders()) == ("{actor}が広場からやって来た。", frozenset({"actor"}))

    def test_with_names_keeps_braces_in_a_name_as_letters(self) -> None:
        """呼び名に波括弧が入っていても、プレースホルダーにはならず文字として残る。"""
        text = TextWithUnassignedPeople("{actor}が{item}を拾った。")

        named = text.with_names({"item": DisplayName("{謎}の箱")})

        assert (named.template, named.placeholders()) == ("{actor}が{{謎}}の箱を拾った。", frozenset({"actor"}))

    def test_literal_keeps_braces_in_the_text_as_letters(self) -> None:
        """literal に波括弧の入った文を渡すと、プレースホルダーの無い文になる。"""
        text = TextWithUnassignedPeople.literal("{灯}が消えた。")

        assert (text.template, text.placeholders()) == ("{{灯}}が消えた。", frozenset())


class TestTextWithUnassignedPeopleAboutWithText:
    """about_with_text が、人を名指す文を穴に入れ、入れた文の人と外の文の人を合わせて当てることを保証する。"""

    def test_inserted_text_brings_its_people(self) -> None:
        """「{actor}は{doing}最中だ。」の {doing} に「「{target}」を介抱している」を入れると、{actor} と {target} の両方が当たる。"""
        inner = TextAboutPeople(TextWithUnassignedPeople("「{target}」を介抱している"), {"target": PersonId("bob")})

        about = TextWithUnassignedPeople("{actor}は{doing}最中だ。").about_with_text(
            "doing", inner, {"actor": PersonId("alice")}
        )

        assert about == TextAboutPeople(
            TextWithUnassignedPeople("{actor}は「{target}」を介抱している最中だ。"),
            {"actor": PersonId("alice"), "target": PersonId("bob")},
        )

    def test_text_without_the_placeholder_drops_the_inserted_people(self) -> None:
        """外の文に穴が無いときは、入れる文もその人も使わない。入れる文が同じ {actor} に別の人を当てていても、外の文の人だけを当てる。"""
        inner = TextAboutPeople(TextWithUnassignedPeople("{actor}が探している"), {"actor": PersonId("bob")})

        about = TextWithUnassignedPeople("{actor}は手が離せなかった。").about_with_text(
            "doing", inner, {"actor": PersonId("alice")}
        )

        assert about == TextAboutPeople(
            TextWithUnassignedPeople("{actor}は手が離せなかった。"), {"actor": PersonId("alice")}
        )

    def test_same_placeholder_naming_two_people_raises(self) -> None:
        """入れる文と外の文が同じ穴 {actor} に別の人を当てると PlaceholderNamesTwoPeopleException を投げる。"""
        inner = TextAboutPeople(TextWithUnassignedPeople("{actor}が探している"), {"actor": PersonId("bob")})

        with pytest.raises(PlaceholderNamesTwoPeopleException):
            TextWithUnassignedPeople("{actor}は{doing}最中だ。").about_with_text(
                "doing", inner, {"actor": PersonId("alice")}
            )
