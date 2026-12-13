from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, TypeVar, final

from ai_rpg_world.game_world.application.committed_events_distributor import CommittedEventsDistributor
from ai_rpg_world.game_world.application.world_store import WorldSession, WorldStore
from ai_rpg_world.game_world.domain.world_consistency import DeadPeopleSettled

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
        except BaseException:
            session.roll_back()
            with_changes.discard()
            raise
        try:
            parts = session.commit_in_parts()
        except BaseException:
            with_changes.discard()
            raise
        # 受け口とハンドラは確定した世界を読むので、食い違いはそれらが読む前に、生んだ確定の直後で止める (#2532)
        self._require_consistent()
        # 部分ごとに配る。確定の中身で区切り方が決まるので、時間の経過と落ち着かせを混ぜると届き方が変わる (D2206)
        for part in parts:
            self._distributor.distribute(part)
        with_changes.hand_off()
        return result

    def _require_consistent(self) -> None:
        reading = self._store.session()
        try:
            DeadPeopleSettled.require(reading.facts())
        finally:
            reading.roll_back()
