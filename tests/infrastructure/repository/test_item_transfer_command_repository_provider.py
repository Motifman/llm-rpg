"""give_item用providerが同じtransaction資源だけを公開する契約。"""

from __future__ import annotations

import pytest
from tests.application.world_graph.test_spot_graph_item_transfer_service import (
    PLAYER_ID,
    SPOT_ID,
    _make_graph_with_player,
)

from ai_rpg_world.application.common.command_scope_factory import CommandScopeFactory
from ai_rpg_world.application.common.exceptions import CommandScopeStateException
from ai_rpg_world.infrastructure.events.command_event_dispatcher import CommandEventDispatcher
from ai_rpg_world.infrastructure.repository.in_memory_data_store import InMemoryDataStore
from ai_rpg_world.infrastructure.repository.in_memory_item_transfer_command_repository_provider import (
    InMemoryItemTransferCommandRepositoryProviderFactory,
)
from ai_rpg_world.infrastructure.repository.in_memory_spot_graph_repository import InMemorySpotGraphRepository
from ai_rpg_world.infrastructure.unit_of_work.command_scope_transaction_adapter import (
    InMemoryUnitOfWorkTransactionFactory,
)
from ai_rpg_world.infrastructure.unit_of_work.rollback_participant_transaction_adapter import (
    RollbackParticipantTransactionFactory,
)


def _dispatcher() -> CommandEventDispatcher:
    return CommandEventDispatcher(failure_observer=lambda *args: None)


class _Participant:
    """provider接続だけを検証するための単純なrollback参加資源。"""

    rollback_resource = object()

    def acquire_rollback_ownership(self) -> None:
        return

    def release_rollback_ownership(self) -> None:
        return

    def take_rollback_snapshot(self) -> None:
        return None

    def restore_rollback_snapshot(self, snapshot: object) -> None:
        return

    def poison_after_rollback_failure(self, error: BaseException) -> None:
        return


def test_in_memory_provider_rejects_repository_use_after_scope() -> None:
    """インメモリproviderのrepositoryはcommand終了後に再利用できない。"""
    dispatcher = _dispatcher()
    factory = CommandScopeFactory(
        RollbackParticipantTransactionFactory(
            InMemoryUnitOfWorkTransactionFactory(InMemoryDataStore()),
            participants=(_Participant(),),
        ),
        sync_dispatcher=dispatcher,
        after_commit_handoff=dispatcher,
        repository_provider_factory=(
            InMemoryItemTransferCommandRepositoryProviderFactory(
                InMemorySpotGraphRepository(_make_graph_with_player(SPOT_ID, (PLAYER_ID,)))
            )
        ),
    )

    with factory.create() as context:
        inventories = context.repositories.player_inventories
        interiors = context.repositories.spot_interiors
        assert not hasattr(context.repositories.spot_graph, "save")

    with pytest.raises(CommandScopeStateException):
        inventories.find_by_id(PLAYER_ID)
    with pytest.raises(CommandScopeStateException):
        interiors.find_by_spot_id(SPOT_ID)
