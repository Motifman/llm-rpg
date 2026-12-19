from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, final

from ai_rpg_world.game_world.domain.action.argument_declaration import ArgumentDeclaration, TextArgument
from ai_rpg_world.game_world.domain.action.offered_action import (
    OfferedFreeText,
    OfferedInput,
    OfferedItemPick,
    OfferedStep,
    OfferedValue,
)
from ai_rpg_world.game_world.domain.action.unfound_listener import (
    ListenerGone,
    ListenerNextDoor,
    ListenerNotFound,
    ListenerUnseenInTheDark,
    UnfoundListener,
    UnnamedListener,
)
from ai_rpg_world.game_world.domain.objects_and_items.item_instance_id import ItemInstanceId
from ai_rpg_world.game_world.domain.people import PeopleAsSeen, PeopleSeenBy, PersonRef
from ai_rpg_world.game_world.domain.people.person_handle import PersonHandle
from ai_rpg_world.game_world.domain.perception.names_in_world import NamesInWorld
from ai_rpg_world.game_world.domain.perception.nothing_in_view import NothingInView
from ai_rpg_world.game_world.domain.perception.surroundings import VisibleSurroundings
from ai_rpg_world.game_world.domain.value_object import DisplayName, PersonId
from ai_rpg_world.game_world.domain.whereabouts import PersonBody

if TYPE_CHECKING:
    from ai_rpg_world.game_world.domain.condition.world_facts import WorldFacts
    from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign

_SOMEONE_IN_THE_DARK = DisplayName("暗がりの誰か")
_ABSTAIN = DisplayName("棄権")
_NOT_TOWARD_ANYONE = DisplayName("誰にも向けない")


@final
class ChoiceWording:
    def __init__(
        self,
        actor: PersonId,
        design: WorldDesign,
        facts: WorldFacts,
        people: PeopleAsSeen,
        items_seen_on: Mapping[PersonId, tuple[ItemInstanceId, ...]],
    ) -> None:
        self._actor = actor
        self.design = design
        self.facts = facts
        self.people = people
        self._items_seen_on = items_seen_on

    @classmethod
    def for_person(cls, actor: PersonId, facts: WorldFacts, design: WorldDesign) -> ChoiceWording:
        seen = VisibleSurroundings.seen_by_person(actor, facts, design)
        return cls.seeing(actor, design, facts, PeopleSeenBy.in_world(actor, facts), seen)

    @classmethod
    def seeing(
        cls,
        actor: PersonId,
        design: WorldDesign,
        facts: WorldFacts,
        people: PeopleAsSeen,
        seen: VisibleSurroundings | NothingInView,
    ) -> ChoiceWording:
        if isinstance(seen, NothingInView):
            return cls(actor, design, facts, people, {})
        register = facts.people_register()
        by_handle = {register.handle_of(person): person for person in facts.people()}
        items_seen_on = {
            by_handle[shown.person.handle]: shown.visible_items
            for shown in (*seen.people, *seen.bodies)
            if isinstance(shown.person, PersonRef)
        }
        return cls(actor, design, facts, people, items_seen_on)

    def person(self, person: PersonId) -> PersonRef:
        return self.people.ref_of(person)

    def someone_in_the_dark(self) -> DisplayName:
        return _SOMEONE_IN_THE_DARK

    def abstain(self) -> DisplayName:
        return _ABSTAIN

    def not_toward_anyone(self) -> DisplayName:
        return _NOT_TOWARD_ANYONE

    def listener_not_offered(
        self, written: PersonHandle | str, offered: frozenset[PersonHandle]
    ) -> UnfoundListener | None:
        register = self.facts.people_register()
        candidates = self._people_written_as(written)
        if any(register.handle_of(person) in offered for person in candidates):
            return None
        listener: PersonId | UnnamedListener = candidates[0] if candidates else UnnamedListener()
        seen = VisibleSurroundings.seen_by_person(self._actor, self.facts, self.design)
        # 通路の向こうに見えている人は、去ったのでも見失ったのでもない。どこにいるかを伝えれば、そこへ行くかを選べる
        if isinstance(seen, VisibleSurroundings) and isinstance(listener, PersonId):
            next_spot = seen.next_spot_where_seen(register.handle_of(listener))
            if next_spot is not None:
                return ListenerNextDoor(listener, NamesInWorld(self.facts).spot_name(next_spot))
        # 暗がりでは、相手がまだいるのか去ったのかを話し手は知りえないので、見えなかったことだけを伝える
        if isinstance(seen, VisibleSurroundings) and not seen.identifies_people():
            return ListenerUnseenInTheDark(listener)
        if isinstance(listener, PersonId) and self._is_with(listener):
            # 明るい場所で一緒にいるのに選べない人 (倒れている人など) は、場面に見えているので外さずに断る
            return None
        # 人の印で書けるのは、話し手が選んだ時点で場面か通路の向こうに見えていた人なので、いま一緒にもおらず隣にも見えなければ去ったと言える
        if isinstance(written, PersonHandle) and isinstance(listener, PersonId):
            return ListenerGone(listener)
        return ListenerNotFound(listener)

    def _people_written_as(self, written: PersonHandle | str) -> tuple[PersonId, ...]:
        others = tuple(person for person in self.facts.people() if person != self._actor)
        if isinstance(written, PersonHandle):
            register = self.facts.people_register()
            return tuple(person for person in others if register.handle_of(person) == written)
        return tuple(person for person in others if self._goes_by(person, written))

    def _goes_by(self, person: PersonId, written: str) -> bool:
        if not self.facts.people_register().has_name(person):
            return False
        name = self.people.ref_of(person).visible_name
        return isinstance(name, DisplayName) and name.text == written.strip()

    def _is_with(self, person: PersonId) -> bool:
        actor = self.facts.vitals(self._actor).occupant_in_world(self.facts.rules().departed_persons_act)
        return self.facts.whereabouts().are_together(actor, PersonBody(person))

    def item(self, value: OfferedValue, item: ItemInstanceId) -> OfferedStep:
        return OfferedStep(value, NamesInWorld(self.facts).item_name(item), item)

    # 品物の引数がどの品物を指すかは、まだ宣言に書かれていない (#2247)。人への操作は相手の見えている持ち物、
    # 暗がりの相手は持ち物が見えないので無し、ほかは自分の持ち物から出す。決め方を変えるときはこの 3 つだけを直す。
    def arguments_on_things(self, declared: tuple[ArgumentDeclaration, ...]) -> tuple[OfferedInput, ...]:
        return self._arguments(declared, self.facts.inventory(self._actor).items())

    def arguments_toward(self, declared: tuple[ArgumentDeclaration, ...], person: PersonId) -> tuple[OfferedInput, ...]:
        return self._arguments(declared, self._items_seen_on.get(person, ()))

    def arguments_toward_unseen(self, declared: tuple[ArgumentDeclaration, ...]) -> tuple[OfferedInput, ...]:
        return self._arguments(declared, ())

    def _arguments(
        self, declared: tuple[ArgumentDeclaration, ...], items: tuple[ItemInstanceId, ...]
    ) -> tuple[OfferedInput, ...]:
        return tuple(self._argument(argument, items) for argument in declared)

    def _argument(self, argument: ArgumentDeclaration, items: tuple[ItemInstanceId, ...]) -> OfferedInput:
        value = OfferedValue(argument.name.value, argument.writes.text)
        if isinstance(argument.kind, TextArgument):
            return OfferedFreeText(value, writes=argument.writes)
        return OfferedItemPick(value, tuple(self.item(value, item) for item in items), argument.writes)
