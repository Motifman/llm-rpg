from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from typing import Protocol, TypeVar, final

from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.world_store import WorldSession, WorldStore
from ai_rpg_world.game_world.domain.exception.game_world_exception import WorldRefusal

_Result = TypeVar("_Result")


class ChangesCommittedWithTheWorld(Protocol):
    """世界の外の変更で、世界と同じトランザクションで確定させたいもの。世界はその中身を知らない。"""

    def write(self) -> None:
        """世界の確定の直前に、開いている世界のトランザクションの中で書く。"""
        ...

    def hand_off(self) -> None:
        """世界が確定し、世界のイベントを配り終えたあとに、自分のイベントを配る。"""
        ...

    def discard(self) -> None:
        """世界が巻き戻ったときに、手元に持った変更を捨てる。"""
        ...


@final
class _NoOtherChanges:
    def write(self) -> None:
        pass

    def hand_off(self) -> None:
        pass

    def discard(self) -> None:
        pass


NO_OTHER_CHANGES: ChangesCommittedWithTheWorld = _NoOtherChanges()


@final
class CommandScope:
    def __init__(self, store: WorldStore, distributor: CommittedEventsDistributor) -> None:
        self._store = store
        self._distributor = distributor
        self._refusals: Counter[str] = Counter()

    @property
    def refusals(self) -> Mapping[str, int]:
        return dict(self._refusals)

    def run(
        self,
        work: Callable[[WorldSession], _Result],
        *,
        with_changes: ChangesCommittedWithTheWorld = NO_OTHER_CHANGES,
    ) -> _Result:
        session = self._store.session()
        try:
            result = work(session)
            with_changes.write()
        except WorldRefusal as refusal:
            session.roll_back()
            with_changes.discard()
            self._refusals[refusal.error_code] += 1
            raise
        except BaseException:
            session.roll_back()
            with_changes.discard()
            raise
        try:
            parts = session.commit_in_parts()
        except BaseException:
            with_changes.discard()
            raise
        # 部分ごとに配る。確定の中身で区切り方が決まるので、時間の経過と落ち着かせを混ぜると届き方が変わる (D2206)
        for part in parts:
            self._distributor.distribute(part)
        with_changes.hand_off()
        return result
