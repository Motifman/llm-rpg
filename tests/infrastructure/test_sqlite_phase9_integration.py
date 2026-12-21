"""Phase 9 integration checks for the unified SQLite game DB."""

from __future__ import annotations

import sqlite3

import pytest

from ai_rpg_world.application.common.aggregate_event_sink import CommandContextAggregateEventSink
from ai_rpg_world.application.common.command_scope import CommandScope
from ai_rpg_world.application.social.social_sqlite_wiring import (
    attach_social_sqlite_repositories,
)
from ai_rpg_world.domain.sns.aggregate.user_aggregate import UserAggregate
from ai_rpg_world.domain.sns.value_object.user_id import UserId
from ai_rpg_world.eventing import DeliveryChannel, DeliveryGuarantee, DomainEvent
from ai_rpg_world.infrastructure.events.command_event_dispatcher import CommandEventDispatcher
from ai_rpg_world.infrastructure.unit_of_work.command_scope_transaction_adapter import (
    SqliteUnitOfWorkTransactionAdapter,
)
from ai_rpg_world.infrastructure.unit_of_work.sqlite_unit_of_work import (
    SqliteUnitOfWork,
)


def test_event_sink_collects_events_inside_sqlite_scope() -> None:
    """SQLite の保存時に収集したイベントは、確定するまで届かず確定後に届く。"""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    dispatcher = CommandEventDispatcher(failure_observer=lambda *args: pytest.fail("配送失敗"))
    received: list[DomainEvent] = []
    dispatcher.register_after_commit(
        DomainEvent,
        received.append,
        channel=DeliveryChannel.INTEGRATION,
        guarantee=DeliveryGuarantee.BEST_EFFORT,
    )
    transaction = SqliteUnitOfWork(connection=conn)
    scope = CommandScope(
        SqliteUnitOfWorkTransactionAdapter(transaction),
        sync_dispatcher=dispatcher,
        after_commit_handoff=dispatcher,
    )
    try:
        with scope as context:
            sink = CommandContextAggregateEventSink(context, is_active=transaction.is_in_transaction)
            social = attach_social_sqlite_repositories(transaction.connection, event_sink=sink)
            social.users.save(
                UserAggregate.create_new_user(
                    user_id=UserId(10),
                    user_name="phase9",
                    display_name="Phase 9",
                    bio="integration",
                )
            )
            assert received == []
        assert len(received) >= 1
    finally:
        conn.close()
