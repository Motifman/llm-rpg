"""Being 集約が、人柄と所属を持ち、所属を付け外ししても ID と人柄を保つことを保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.being.contract import EnvironmentEntry, Introduction
from ai_rpg_world.being.domain.being import Being
from ai_rpg_world.being.domain.being_attachment import BeingAttachment
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.domain.being.exception.being_exceptions import (
    BeingAlreadyAttachedException,
    BeingIntroducedToItselfException,
    BeingNotAttachedException,
    BeingValidationException,
)
from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.domain.world.value_object.world_id import WorldId


def _persona() -> Persona:
    return Persona(name="アダ", first_person="わたし")


def _attachment(world: int = 1, player: int = 2) -> BeingAttachment:
    return BeingAttachment(environment_id=f"w{world}p{player}", environment_name="廃坑の山村")


class TestBeingConstruction:
    """Being 集約のコンストラクタ挙動。"""

    def test_being_without_attachment_is_detached(self) -> None:
        """attachment を省略すれば未 attach 状態で生成される。"""
        being = Being(being_id=BeingId("ada"), persona=_persona())
        assert being.being_id == BeingId("ada")
        assert being.persona == _persona()
        assert being.attachment is None
        assert being.is_attached is False

    def test_attachment_can_create(self) -> None:
        """初期から attachment 付きで生成できる。"""
        being = Being(
            being_id=BeingId("ada"),
            persona=_persona(),
            attachment=_attachment(),
        )
        assert being.attachment == _attachment()
        assert being.is_attached is True

    def test_non_being_id_is_rejected(self) -> None:
        """being_id が BeingId でなければ BeingValidationException を投げる。"""
        with pytest.raises(BeingValidationException, match="being_id"):
            Being(being_id="ada", persona=_persona())  # type: ignore[arg-type]

    def test_non_persona_is_rejected(self) -> None:
        """persona が Persona でなければ BeingValidationException を投げる。"""
        with pytest.raises(BeingValidationException, match="persona"):
            Being(being_id=BeingId("ada"), persona="アダ")  # type: ignore[arg-type]

    def test_non_attachment_is_rejected(self) -> None:
        """attachment が BeingAttachment でも None でもなければ BeingValidationException を投げる。"""
        with pytest.raises(BeingValidationException, match="attachment"):
            Being(
                being_id=BeingId("ada"),
                persona=_persona(),
                attachment="not-a-vo",  # type: ignore[arg-type]
            )

    def test_initial_state_has_no_events(self) -> None:
        """AggregateRoot 由来の event リストは初期空。"""
        being = Being(being_id=BeingId("ada"), persona=_persona())
        assert being.get_events() == []


class TestBeingAttachDetach:
    """Being.attach / detach の挙動。"""

    def test_attach_attachment_updated(self) -> None:
        """attach 後に attachment と is_attached が更新される。"""
        being = Being(being_id=BeingId("ada"), persona=_persona())
        being.attach(_attachment())
        assert being.attachment == _attachment()
        assert being.is_attached is True

    @pytest.mark.parametrize("world, player", [(1, 2), (2, 2), (2, 99)])
    def test_attach_raises_exception(self, world: int, player: int) -> None:
        """接続済みなら同じ対・別の対への接続を拒否し、元の接続を保持する。"""
        previous = _attachment(world=1, player=2)
        being = Being(being_id=BeingId("ada"), persona=_persona(), attachment=previous)
        assert being.attachment == previous
        assert being.is_attached is True

        with pytest.raises(BeingAlreadyAttachedException):
            being.attach(_attachment(world=world, player=player))

        assert being.attachment == previous
        assert being.is_attached is True

    @pytest.mark.parametrize("initially_attached", [False, True])
    def test_attach_non_attachment_is_rejected(self, initially_attached: bool) -> None:
        """接続の型違反を拒否しても、未接続・既接続いずれの元状態も変えない。"""
        previous = _attachment() if initially_attached else None
        being = Being(being_id=BeingId("ada"), persona=_persona(), attachment=previous)
        assert being.attachment == previous
        assert being.is_attached is initially_attached

        with pytest.raises(BeingValidationException, match="attachment"):
            being.attach("not-a-vo")  # type: ignore[arg-type]

        assert being.attachment == previous
        assert being.is_attached is initially_attached

    def test_detach_clears_attachment(self) -> None:
        """入っている Being を外すと、所属が無くなり、未接続になる。"""
        being = Being(being_id=BeingId("ada"), persona=_persona(), attachment=_attachment())

        being.detach()

        assert being.attachment is None
        assert being.is_attached is False

    def test_detach_when_not_attached_raises(self) -> None:
        """どこにも入っていない Being を外そうとすると、BeingNotAttachedException で断り、未接続のまま。"""
        being = Being(being_id=BeingId("ada"), persona=_persona())

        with pytest.raises(BeingNotAttachedException):
            being.detach()

        assert being.attachment is None

    @pytest.mark.parametrize("world, player", [(2, 2), (2, 99)])
    def test_switching_attachments_preserves_id_and_persona(self, world: int, player: int) -> None:
        """世界だけ替える場合も身体も替える場合も、解除中と接続後に ID と人柄が残る。"""
        being_id = BeingId("ada")
        persona = Persona(name="アダ", first_person="わたし", traits=("慎重",))
        previous = _attachment(world=1, player=2)
        destination = _attachment(world=world, player=player)
        being = Being(being_id=being_id, persona=persona, attachment=previous)

        being.detach()
        assert being.attachment is None
        assert being.is_attached is False
        assert being.being_id == being_id
        assert being.persona == persona

        being.attach(destination)
        assert being.attachment == destination
        assert being.is_attached is True
        assert being.being_id == being_id
        assert being.persona == persona


class TestBeingMoveTo:
    """Being.move_to が、入っているかどうかを外に聞かせずに、所属を移すことを保証する。"""

    @pytest.mark.parametrize("world, player", [(1, 2), (2, 2), (2, 99)])
    def test_attached_being_moves_to_the_new_attachment(self, world: int, player: int) -> None:
        """入っている Being は、同じ所属も別の所属も、外してから新しい所属に入る。ID と人柄は変わらない。"""
        persona = _persona()
        being = Being(being_id=BeingId("ada"), persona=persona, attachment=_attachment(world=1, player=2))

        being.move_to(_attachment(world=world, player=player))

        assert being.attachment == _attachment(world=world, player=player)
        assert (being.being_id, being.persona) == (BeingId("ada"), persona)

    def test_detached_being_simply_attaches(self) -> None:
        """どこにも入っていない Being は、そのまま新しい所属に入る。"""
        being = Being(being_id=BeingId("ada"), persona=_persona())

        being.move_to(_attachment())

        assert being.attachment == _attachment()

    @pytest.mark.parametrize("initially_attached", [False, True])
    def test_non_attachment_raises_and_keeps_the_attachment(self, initially_attached: bool) -> None:
        """所属でない値を渡すと BeingValidationException で断り、元の所属を変えない。"""
        previous = _attachment() if initially_attached else None
        being = Being(being_id=BeingId("ada"), persona=_persona(), attachment=previous)

        with pytest.raises(BeingValidationException, match="attachment"):
            being.move_to("not-a-vo")  # type: ignore[arg-type]

        assert being.attachment == previous


class TestBeingEnter:
    """Being.enter が、取り決めの環境の名前で環境に入り、自分を紹介する取り決めを断ることを保証する。"""

    def test_enter_attaches_with_entry_environment_name(self) -> None:
        """取り決めの環境の名前「廃坑の山村」と識別子 mine#1 で入ると、その識別子と名前の環境に入っている。"""
        being = Being(BeingId("being_ada"), _persona())

        being.enter(
            "mine#1", EnvironmentEntry(environment_name="廃坑の山村", introductions=(Introduction(name="ボブ"),))
        )

        assert being.attachment == BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村")

    def test_known_facts_of_the_entry_stay_with_the_attachment(self) -> None:
        """取り決めの「この世界で知っていること」は、入った環境の居場所が持つ。人柄には混ざらない。"""
        being = Being(BeingId("being_ada"), _persona())

        being.enter("mine#1", EnvironmentEntry(environment_name="廃坑の山村", known_facts="金庫の番号は 1907 だ。"))

        assert being.attachment == BeingAttachment(
            environment_id="mine#1", environment_name="廃坑の山村", known_facts="金庫の番号は 1907 だ。"
        )
        assert being.persona == _persona()

    def test_known_facts_do_not_follow_into_the_next_environment(self) -> None:
        """廃坑の山村を離れて遭難の島に入ると、山村で知っていた金庫の番号は持ち越さない。"""
        being = Being(BeingId("being_ada"), _persona())
        being.enter("mine#1", EnvironmentEntry(environment_name="廃坑の山村", known_facts="金庫の番号は 1907 だ。"))

        being.detach()
        being.enter("island#1", EnvironmentEntry(environment_name="遭難の島"))

        assert being.attachment == BeingAttachment(environment_id="island#1", environment_name="遭難の島")

    def test_introduction_to_itself_is_refused_and_being_stays_outside(self) -> None:
        """紹介に自分の名前「アダ」があると BeingIntroducedToItselfException を投げ、どの環境にも入らない。"""
        being = Being(BeingId("being_ada"), _persona())

        with pytest.raises(BeingIntroducedToItselfException):
            being.enter(
                "mine#1", EnvironmentEntry(environment_name="廃坑の山村", introductions=(Introduction(name="アダ"),))
            )

        assert being.attachment is None


class TestWhereTheBeingIs:
    """Being に、いま入っている環境の名前とその環境で知っていることを問えることを保証する。"""

    def test_attached_being_answers_its_environment_name_and_known_facts(self) -> None:
        """廃坑の山村に入っている Being は、環境の名前「廃坑の山村」と、そこで知っていること「坑道は暗い。」を答える。"""
        being = Being(
            BeingId("gen"),
            Persona(name="ゲン"),
            BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村", known_facts="坑道は暗い。"),
        )

        assert (being.current_environment_name(), being.known_facts_here()) == ("廃坑の山村", "坑道は暗い。")

    def test_attached_being_without_known_facts_answers_none(self) -> None:
        """知っていることの無い環境に入っている Being は、知っていることに None を答える。"""
        being = Being(
            BeingId("gen"),
            Persona(name="ゲン"),
            BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村"),
        )

        assert being.known_facts_here() is None

    def test_being_outside_any_environment_refuses_both_questions(self) -> None:
        """どの環境にも入っていない Being に環境の名前や知っていることを問うと、BeingNotAttachedException を投げる。"""
        being = Being(BeingId("gen"), Persona(name="ゲン"))

        with pytest.raises(BeingNotAttachedException):
            being.current_environment_name()
        with pytest.raises(BeingNotAttachedException):
            being.known_facts_here()


class TestBeingMemento:
    """Being の memento が、人柄と居場所をそのまま作り直せることを保証する (#2346)。"""

    @pytest.mark.parametrize("attached", [True, False])
    def test_memento_round_trips_whether_attached_or_not(self, attached: bool) -> None:
        """環境に入っている Being も入っていない Being も、memento から作り直すと memento が元と同じ。"""
        being = Being(BeingId("ada"), _persona(), _attachment() if attached else None)

        restored = Being.from_memento(being.memento())

        assert restored.memento() == being.memento()
        assert (restored.being_id, restored.persona, restored.attachment) == (
            being.being_id,
            being.persona,
            being.attachment,
        )
        assert restored.get_events() == []
