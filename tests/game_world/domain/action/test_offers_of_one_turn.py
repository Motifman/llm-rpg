from __future__ import annotations

import pytest

from ai_rpg_world.being.contract import (
    ActionChoice,
    ActionChoices,
    FreeText,
    PersonInText,
    PickOne,
    TextWithPeople,
    UnavailableAction,
)
from ai_rpg_world.game_world.domain.action.available_actions import Doable, NotNow, NotYet
from ai_rpg_world.game_world.domain.action.offered_action import (
    BALLOT,
    CONTENT,
    DECISION,
    DESTINATION,
    HOW,
    INTERACTION_TARGET,
    ITEM,
    LISTENER,
    REACH,
    SECTION_MOVE,
    ActionChoiceKind,
    OfferedAction,
    OfferedFreeText,
    OfferedItemPick,
    OfferedStep,
    OfferedValue,
)
from ai_rpg_world.game_world.domain.action.offers_of_one_turn import OffersOfOneTurn
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import NoVisibleName, PersonRef, TextAboutPeople, TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.people.person_handle import PersonHandle
from ai_rpg_world.game_world.domain.value_object import DescriptionText, DisplayName, PersonId

_SAYO = PersonId("sayo")
_SAYO_AS_SEEN = PersonRef(PersonHandle(2), DescriptionText("綿入れを着込んだ若い娘"), DisplayName("サヨ"))
_STRANGER = PersonRef(PersonHandle(7), DescriptionText("煤けた上着の男"), NoVisibleName())
_OIL = DisplayName("カンテラの油")


class _SeenByGen:
    def ref_of(self, person: PersonId) -> PersonRef:
        return _SAYO_AS_SEEN

    def in_text(self, person: PersonId) -> PersonRef:
        return _SAYO_AS_SEEN

    def knowing(self, person: PersonId) -> _SeenByGen:
        return self


def _choices(*offers: tuple[OfferedAction, Doable | NotYet | NotNow]) -> ActionChoices:
    return OffersOfOneTurn(
        offers, _SeenByGen(), {kind: f"{kind.label}。" for kind in ActionChoiceKind}, "※ 注記。"
    ).as_action_choices()


def _choice(choices: ActionChoices, kind: ActionChoiceKind) -> ActionChoice:
    return next(choice for choice in choices.choices if choice.name == kind.choice_name)


def _not_now(text: str, people: dict[str, PersonId] | None = None) -> NotNow:
    return NotNow(TextAboutPeople(TextWithUnassignedPeople(text), people or {}))


def _drop(item: str) -> OfferedAction:
    return OfferedAction(ActionChoiceKind.DROP_ITEM, (OfferedStep(ITEM, _OIL, ItemInstanceId(item)),))


def _toward_the_stranger(how: str) -> OfferedAction:
    return OfferedAction(
        ActionChoiceKind.INTERACT,
        (OfferedStep(INTERACTION_TARGET, _STRANGER), OfferedStep(HOW, DisplayName(how))),
    )


class TestOffersOfOneTurn:
    """OffersOfOneTurn が、行為の試みごとの道筋を、行動の種類ごとの木にまとめて契約の型にする決まりを保証する。"""

    def test_every_choice_is_offered_even_without_any_attempt(self) -> None:
        """試みが 1 つも無くても、15 の選択肢が並び、候補のある行動はどれも選べない。候補の要らない探す・待つ・名乗るは選べる。"""
        choices = _choices()

        assert len(choices.choices) == len(ActionChoiceKind)
        assert [choice.name for choice in choices.choices if choice.can_be_chosen()] == [
            "explore",
            "wait",
            "introduce_self",
        ]

    def test_outline_of_interact_stays_the_same_with_or_without_the_safe(self) -> None:
        """操作できる物が無いターンと、金庫を番号で開けられるターンで、interact の見取り図 (target・how・say_inline) と takes_details が同じになる。"""
        open_safe = OfferedAction(
            ActionChoiceKind.INTERACT,
            (
                OfferedStep(INTERACTION_TARGET, DisplayName("金庫")),
                OfferedStep(HOW, DisplayName("番号を合わせて開ける")),
            ),
            (OfferedFreeText(OfferedValue("code", "番号")),),
        )

        empty = _choice(_choices(), ActionChoiceKind.INTERACT)
        at_the_safe = _choice(_choices((open_safe, Doable())), ActionChoiceKind.INTERACT)

        assert (empty.outline, empty.takes_details) == (at_the_safe.outline, at_the_safe.takes_details)
        assert [o.name for o in at_the_safe.outline] == ["target", "how", "say_inline"] and at_the_safe.takes_details

    def test_say_inline_is_outlined_on_every_choice_but_speak(self) -> None:
        """行動しながらの一言 (say_inline) は、話すを除くすべての選択肢の見取り図に載る。話すはそれ自体が発言なので載らない (#2377)。"""
        choices = _choices()

        without = [c.name for c in choices.choices if "say_inline" not in {o.name for o in c.outline}]

        assert without == ["speak"]
        assert len(choices.choices) > 1

    def test_say_inline_is_outlined_like_the_old_run(self) -> None:
        """say_inline の見取り図は、古い run と同じ説明・200 字の上限・【直近の出来事】で伏せる言葉「発言」を持つ。"""
        [say_inline] = [o for o in _choice(_choices(), ActionChoiceKind.WAIT).outline if o.name == "say_inline"]

        assert (say_inline.label, say_inline.max_length, say_inline.hidden_as) == (
            "この行動をしながら発する一言 (任意、200 字以内)。書き方は【この世界の決まり】。",
            200,
            "発言",
        )

    def test_only_interact_takes_details(self) -> None:
        """操作の宣言にある引数を details で受けるのは interact だけで、話すときの中身は見取り図の上の段に並ぶ。"""
        choices = _choices()

        assert [choice.name for choice in choices.choices if choice.takes_details] == ["interact"]
        assert [o.name for o in _choice(choices, ActionChoiceKind.SPEAK).outline] == ["reach", "to", "content"]

    def test_only_operation_section_and_vote_arguments_are_listed(self) -> None:
        """場面に出ていない引数として並べるのは、操作 (how)・区画の出入り (move)・決めごと (decision)・選び先 (choice) だけ。"""
        listed = [(c.name, o.name) for c in _choices().choices for o in c.outline if o.listed]

        assert listed == [
            ("set_sub_location", "move"),
            ("interact", "how"),
            ("vote", "decision"),
            ("vote", "choice"),
        ]

    def test_speech_reach_has_the_same_three_values_every_turn(self) -> None:
        """話し方は、ささやく相手がいないターンも、ふつうの声で話す・叫ぶ・ささやくの 3 つを固定の値に持つ。"""
        [reach] = [o for o in _choice(_choices(), ActionChoiceKind.SPEAK).outline if o.name == "reach"]

        assert reach.fixed_values == ("ふつうの声で話す", "叫ぶ", "ささやく")

    def test_listing_note_is_passed_with_the_choices(self) -> None:
        """場面から書き写す引数の書き方を伝える注記は、選択肢の並びと一緒に渡る。"""
        assert _choices().note == "※ 注記。"

    def test_not_now_operation_still_says_what_it_asks_for(self) -> None:
        """いまできない「奪う」も、選べたなら求めたはずの品物の引数を、何を書くかの言葉つきで asks に持つ。"""
        loot = OfferedAction(
            ActionChoiceKind.INTERACT,
            (OfferedStep(INTERACTION_TARGET, _STRANGER), OfferedStep(HOW, DisplayName("奪う"))),
            (OfferedItemPick(OfferedValue("item", "item"), (), DisplayName("奪う品の名前")),),
        )

        interact = _choice(_choices((loot, _not_now("相手は動いている"))), ActionChoiceKind.INTERACT)

        assert [u.asks for u in interact.unavailable] == [(FreeText(name="item", label="item", writes="奪う品の名前"),)]

    def test_operation_waiting_for_time_stays_in_its_place_with_a_note(self) -> None:
        """まだできない「殴りかかる」は、いまできる「抜き取る」より先に世界が並べたなら、その順のまま注記つきの候補になり、いまできない道筋には入らない (#2702)。"""
        strike, pick = (_toward_the_stranger(how) for how in ("殴りかかる", "抜き取る"))

        interact = _choice(
            _choices((strike.with_note("まだできない"), NotYet()), (pick, Doable())), ActionChoiceKind.INTERACT
        )

        [targets] = interact.values
        assert isinstance(targets, PickOne)
        [how] = targets.candidates[0].values
        assert isinstance(how, PickOne)
        assert [(c.label, c.note) for c in how.candidates] == [("殴りかかる", "まだできない"), ("抜き取る", None)]
        assert (targets.candidates[0].note, interact.unavailable) == (None, ())

    @pytest.mark.parametrize("doable_first", [True, False])
    def test_name_that_is_also_doable_has_no_note(self, doable_first: bool) -> None:
        """同じ名前の候補が、まだできないものといまできるものの両方から来るときは、並んだ順によらず注記を付けない。"""
        strike = _toward_the_stranger("殴りかかる")
        both: list[tuple[OfferedAction, Doable | NotYet]] = [
            (strike.with_note("まだできない"), NotYet()),
            (strike, Doable()),
        ]

        interact = _choice(_choices(*(reversed(both) if doable_first else both)), ActionChoiceKind.INTERACT)

        [targets] = interact.values
        assert isinstance(targets, PickOne)
        [how] = targets.candidates[0].values
        assert isinstance(how, PickOne) and [c.note for c in how.candidates] == [None]

    def test_section_move_is_shown_under_the_section_name_whether_doable_or_not(self) -> None:
        """籠に乗り込む (いまできる) と籠から降りる (いまできない) は、どちらも並べるときの頭に区画の名前を持つ。"""
        cage = DisplayName("昇降機の籠")
        board = OfferedAction(
            ActionChoiceKind.SET_SUB_LOCATION,
            (OfferedStep(SECTION_MOVE, DisplayName("籠に乗り込む"), shown_under=cage),),
        )
        leave = OfferedAction(
            ActionChoiceKind.SET_SUB_LOCATION,
            (OfferedStep(SECTION_MOVE, DisplayName("籠から降りる"), shown_under=cage),),
        )

        move = _choice(
            _choices((board, Doable()), (leave, _not_now("籠に乗っていない"))), ActionChoiceKind.SET_SUB_LOCATION
        )

        [pick] = move.values
        assert isinstance(pick, PickOne)
        assert [c.shown_under for c in pick.candidates] == ["昇降機の籠"]
        assert [u.shown_under for u in move.unavailable] == ["昇降機の籠"]

    def test_choice_after_a_decision_that_may_end_early_says_what_leaving_it_out_means(self) -> None:
        """決めごとだけで止める道筋 (棄権) があると、その決めごとの下の選び先は、「choice を省くと棄権」という補足を持つ。"""
        decision = OfferedStep(DECISION, DisplayName("誰を残すか"))
        abstain = OfferedAction(ActionChoiceKind.VOTE, (decision,), ends_early_as=DisplayName("棄権"))
        for_sayo = OfferedAction(ActionChoiceKind.VOTE, (decision, OfferedStep(BALLOT, _SAYO_AS_SEEN)))

        vote = _choice(_choices((for_sayo, Doable()), (abstain, Doable())), ActionChoiceKind.VOTE)

        [decisions] = vote.values
        assert isinstance(decisions, PickOne)
        [ballot] = decisions.candidates[0].values
        assert isinstance(ballot, PickOne) and ballot.omission_note == "choice を省くと棄権"

    def test_choice_after_a_decision_that_cannot_end_early_has_no_meaning_for_leaving_it_out(self) -> None:
        """棄権の道筋が無ければ、選び先は省いたときの補足を持たない。"""
        decision = OfferedStep(DECISION, DisplayName("誰を残すか"))
        for_sayo = OfferedAction(ActionChoiceKind.VOTE, (decision, OfferedStep(BALLOT, _SAYO_AS_SEEN)))

        vote = _choice(_choices((for_sayo, Doable())), ActionChoiceKind.VOTE)

        [decisions] = vote.values
        assert isinstance(decisions, PickOne)
        [ballot] = decisions.candidates[0].values
        assert isinstance(ballot, PickOne) and ballot.omission_note is None

    def test_items_with_the_same_name_become_one_candidate_with_a_count(self) -> None:
        """同じ名前の油 3 つを置く試みは、数 3 の 1 つの候補になる。"""
        drop = _choice(_choices(*((_drop(f"oil_{n}"), Doable()) for n in range(3))), ActionChoiceKind.DROP_ITEM)

        [pick] = drop.values
        assert isinstance(pick, PickOne)
        [oil] = pick.candidates
        assert (oil.label, oil.count) == ("カンテラの油", 3)

    def test_not_now_path_that_is_also_doable_is_not_listed_as_unavailable(self) -> None:
        """同じ名前の油のうち 1 つがいまはできなくても、ほかの油が置けるなら「いまはできない」には並べない。"""
        drop = _choice(
            _choices((_drop("oil_1"), Doable()), (_drop("oil_2"), _not_now("手がふさがっている"))),
            ActionChoiceKind.DROP_ITEM,
        )

        assert drop.unavailable == ()

    def test_action_without_steps_that_is_not_now_is_unavailable_as_a_whole(self) -> None:
        """探すがいまはできないと、道筋の無い「いまはできない」が理由つきで並び、選べない。"""
        explore = _choice(
            _choices((OfferedAction(ActionChoiceKind.EXPLORE), _not_now("手が離せない"))), ActionChoiceKind.EXPLORE
        )

        assert explore.unavailable == (UnavailableAction(picked=(), reason="手が離せない"),)
        assert not explore.can_be_chosen()

    def test_reason_naming_a_person_is_passed_with_the_person_as_seen(self) -> None:
        """サヨを名指す理由は、名前の文字ではなく、見る人から見たサヨの印を持つ文で渡る。同じ理由が 2 つあれば 1 つにまとめる。"""
        whisper = OfferedAction(
            ActionChoiceKind.SPEAK,
            (OfferedStep(REACH, DisplayName("ささやく")), OfferedStep(LISTENER, _SAYO_AS_SEEN)),
            (OfferedFreeText(CONTENT),),
        )
        asleep = _not_now("{target}は眠っている", {"target": _SAYO})

        speak = _choice(_choices((whisper, asleep), (whisper, asleep)), ActionChoiceKind.SPEAK)

        sayo = PersonInText(handle=2, appearance="綿入れを着込んだ若い娘", visible_name="サヨ")
        assert speak.unavailable == (
            UnavailableAction(
                picked=("ささやく", sayo),
                argument="to",
                reason=TextWithPeople(template="{target}は眠っている", people={"target": sayo}),
            ),
        )

    def test_people_are_told_apart_by_their_marks_not_by_how_they_look(self) -> None:
        """名前の見えない人は、見た目が同じでも印で別の候補になり、名前を持たない人として渡る。"""
        tap = OfferedAction(
            ActionChoiceKind.INTERACT,
            (
                OfferedStep(INTERACTION_TARGET, _STRANGER),
                OfferedStep(OfferedValue("how", "操作"), DisplayName("肩を叩く")),
            ),
        )

        interact = _choice(_choices((tap, Doable())), ActionChoiceKind.INTERACT)

        [pick] = interact.values
        assert isinstance(pick, PickOne)
        assert pick.candidates[0].label == PersonInText(handle=7, appearance="煤けた上着の男", visible_name=None)

    def test_path_whose_item_argument_has_no_candidate_is_left_out(self) -> None:
        """品物の引数に候補が 1 つも無い道筋は、選びようがないので候補に入れない。"""
        loot = OfferedAction(
            ActionChoiceKind.INTERACT,
            (
                OfferedStep(INTERACTION_TARGET, DisplayName("暗がりの誰か")),
                OfferedStep(OfferedValue("how", "操作"), DisplayName("奪う")),
            ),
            (OfferedItemPick(OfferedValue("item", "item"), (), DisplayName("品物の名前")),),
        )

        interact = _choice(_choices((loot, Doable())), ActionChoiceKind.INTERACT)

        assert not interact.can_be_chosen()

    def test_destinations_keep_their_order(self) -> None:
        """行き先の候補は、試みの並んだ順に並ぶ。"""
        travels = [
            (OfferedAction(ActionChoiceKind.TRAVEL_TO, (OfferedStep(DESTINATION, DisplayName(name)),)), Doable())
            for name in ("井戸", "鍛冶場", "南の横坑口")
        ]

        travel = _choice(_choices(*travels), ActionChoiceKind.TRAVEL_TO)

        [pick] = travel.values
        assert isinstance(pick, PickOne)
        assert [c.label for c in pick.candidates] == ["井戸", "鍛冶場", "南の横坑口"]


_ALOUD = OfferedStep(REACH, DisplayName("ふつうの声で話す"))
_SPEAK_TO_NO_ONE = OfferedAction(
    ActionChoiceKind.SPEAK, (_ALOUD,), (OfferedFreeText(CONTENT),), ends_early_as=DisplayName("誰にも向けない")
)
_SPEAK_TO_SAYO = OfferedAction(
    ActionChoiceKind.SPEAK, (_ALOUD, OfferedStep(LISTENER, _SAYO_AS_SEEN)), (OfferedFreeText(CONTENT),)
)


class TestValueSharedByAShortAndALongPath:
    """途中で止める道筋と、その先まで進む道筋が同じ自由入力を書くとき、OffersOfOneTurn が浅い方に 1 つだけ置くことを保証する (#2384)。"""

    def test_content_sits_once_under_the_voice_whichever_path_comes_first(self) -> None:
        """相手を決めない話すと、サヨに向かって話すを、どちらの順で渡しても、中身 (content) は「ふつうの声で話す」の下に 1 つだけ置かれ、同じ選択肢になる。"""
        short_first = _choice(
            _choices((_SPEAK_TO_NO_ONE, Doable()), (_SPEAK_TO_SAYO, Doable())), ActionChoiceKind.SPEAK
        )
        long_first = _choice(_choices((_SPEAK_TO_SAYO, Doable()), (_SPEAK_TO_NO_ONE, Doable())), ActionChoiceKind.SPEAK)

        [reach] = short_first.values
        assert isinstance(reach, PickOne)
        [aloud] = reach.candidates
        assert [value.name for value in aloud.values] == ["to", "content"]
        assert short_first == long_first
