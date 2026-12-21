"""SNS の受け手の登録の対応と、確定後の配送を守る。"""

from dataclasses import fields
from unittest.mock import Mock, call

import pytest
from tests.support.command_scope_stack import CommandScopeTestStack

from ai_rpg_world.domain.sns.event import (
    SnsContentLikedEvent,
    SnsPostCreatedEvent,
    SnsReplyCreatedEvent,
    SnsUserBlockedEvent,
    SnsUserFollowedEvent,
    SnsUserSubscribedEvent,
)
from ai_rpg_world.domain.sns.value_object import PostContent, PostId, ReplyId, UserId
from ai_rpg_world.infrastructure.events.sns_event_handler_registry import SnsEventHandlerRegistry
from ai_rpg_world.infrastructure.repository.in_memory_data_store import InMemoryDataStore

_CASES = [
    (SnsUserSubscribedEvent, "notification", "handle_user_subscribed"),
    (SnsUserFollowedEvent, "notification", "handle_user_followed"),
    (SnsPostCreatedEvent, "notification", "handle_post_created"),
    (SnsReplyCreatedEvent, "notification", "handle_reply_created"),
    (SnsContentLikedEvent, "notification", "handle_content_liked"),
    (SnsUserBlockedEvent, "relationship", "handle_user_blocked"),
]


def _stack():
    store = InMemoryDataStore()
    scope = publisher = CommandScopeTestStack(store)
    handlers = {name: Mock() for name in ("notification", "relationship")}
    SnsEventHandlerRegistry(handlers["notification"], handlers["relationship"]).register_command_handlers(
        scope.dispatcher
    )
    return store, scope, publisher, handlers


def _event(event_type, number=1):
    values = dict(
        subscriber_user_id=UserId(1),
        subscribed_user_id=UserId(2),
        follower_user_id=UserId(1),
        followee_user_id=UserId(2),
        blocker_user_id=UserId(1),
        blocked_user_id=UserId(2),
        post_id=PostId(1),
        reply_id=ReplyId(1),
        author_user_id=UserId(1),
        content=PostContent("本文"),
        target_id=PostId(1),
        user_id=UserId(2),
        content_author_id=UserId(1),
    )
    if event_type is SnsReplyCreatedEvent:
        aggregate_id, aggregate_type = ReplyId(number), "ReplyAggregate"
    elif event_type in (SnsPostCreatedEvent, SnsContentLikedEvent):
        aggregate_id, aggregate_type = PostId(number), "PostAggregate"
    else:
        aggregate_id, aggregate_type = UserId(number), "UserAggregate"
    kwargs = {field.name: values[field.name] for field in fields(event_type) if field.name in values}
    return event_type.create(aggregate_id=aggregate_id, aggregate_type=aggregate_type, **kwargs)


@pytest.mark.parametrize("event_type,owner,method", _CASES)
def test_each_event_calls_its_method_after_commit(event_type, owner, method) -> None:
    """SNS の 6 種のイベントは、対応する受け手の対応するメソッドへ、確定後に 1 回だけ渡る。"""
    _, scope, publisher, handlers = _stack()
    event = _event(event_type)
    received = []
    getattr(handlers[owner], method).side_effect = lambda event: received.append(scope.is_in_transaction())
    with scope:
        publisher.publish(event)
        assert received == []
    assert received == [False]
    assert handlers[owner].mock_calls == [getattr(call, method)(event)]
    assert all(not handler.mock_calls for name, handler in handlers.items() if name != owner)


@pytest.mark.parametrize("event_type,owner,method", _CASES)
def test_after_commit_failure_is_traced_and_other_deliveries_continue(event_type, owner, method) -> None:
    """確定後の 6 件の各受け手が失敗しても後続を試し、traceに残して例外を返し、保存は戻さない。"""
    from ai_rpg_world.application.common.exceptions import CommandPostCommitException
    from ai_rpg_world.domain.common.domain_event import BaseDomainEvent, DomainEvent
    from ai_rpg_world.eventing import DeliveryChannel, DeliveryGuarantee

    store, scope, publisher, handlers = _stack()
    failure = RuntimeError("受け手の失敗")
    getattr(handlers[owner], method).side_effect = failure
    delivered = []
    scope.dispatcher.register_after_commit(
        DomainEvent, delivered.append, channel=DeliveryChannel.AUXILIARY, guarantee=DeliveryGuarantee.BEST_EFFORT
    )
    events = [_event(event_type), BaseDomainEvent.create(aggregate_id=1, aggregate_type="Unrelated")]
    changed = store.next_monster_id + 1
    with pytest.raises(CommandPostCommitException) as caught:
        with scope:
            store.next_monster_id = changed
            publisher.publish_all(events)
    assert store.next_monster_id == changed
    assert delivered == events
    assert caught.value.handoff_error is failure
    failures = scope.trace.of_kind("world_tick_unit_failed")
    assert len(failures) == 1
    assert failures[0].payload["target_id"] == event_type.__name__
    assert failures[0].payload["error_message"] == "受け手の失敗"
    assert failures[0].payload["continued"] is True
