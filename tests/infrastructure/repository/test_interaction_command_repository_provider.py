"""物体interaction用providerがscopeと同じ永続化資源だけを使うことを保証する。"""

from __future__ import annotations

import pytest

from ai_rpg_world.application.common.command_scope import CommandContext, CommandScope
from ai_rpg_world.application.common.events import DomainEventCollector
from ai_rpg_world.application.common.exceptions import CommandScopeStateException
from ai_rpg_world.domain.world_graph.aggregate.spot_graph_aggregate import (
    SpotGraphAggregate,
)
from ai_rpg_world.domain.world_graph.value_object.spot_graph_id import SpotGraphId
from ai_rpg_world.infrastructure.repository.in_memory_data_store import InMemoryDataStore
from ai_rpg_world.infrastructure.repository.in_memory_interaction_command_repository_provider import (
    InMemoryInteractionCommandRepositoryProviderFactory,
)
from ai_rpg_world.infrastructure.repository.in_memory_item_spec_repository import (
    InMemoryItemSpecRepository,
)
from ai_rpg_world.infrastructure.repository.in_memory_spot_graph_repository import (
    InMemorySpotGraphRepository,
)
from ai_rpg_world.infrastructure.unit_of_work.command_scope_transaction_adapter import (
    InMemoryUnitOfWorkTransactionAdapter,
)
from ai_rpg_world.infrastructure.unit_of_work.in_memory_unit_of_work import InMemoryUnitOfWork


class _NoOpDispatcher:
    def dispatch(self, event: object, context: object) -> None:
        return

    def handoff(self, events: object) -> None:
        return


def _in_memory_factory() -> InMemoryInteractionCommandRepositoryProviderFactory:
    return InMemoryInteractionCommandRepositoryProviderFactory(
        spot_graph=InMemorySpotGraphRepository(SpotGraphAggregate.empty(SpotGraphId.create(1))),
        item_specs=InMemoryItemSpecRepository(),
    )


def test_in_memory_provider_rejects_repository_use_after_scope_closes() -> None:
    """scope内で取得した物体interaction repositoryは終了後に再利用できない。"""
    store = InMemoryDataStore()
    dispatcher = _NoOpDispatcher()
    scope = CommandScope(
        InMemoryUnitOfWorkTransactionAdapter(InMemoryUnitOfWork(data_store=store)),
        sync_dispatcher=dispatcher,
        after_commit_handoff=dispatcher,
        repository_provider_factory=_in_memory_factory(),
    )

    with scope as context:
        repository = context.repositories.spot_interiors
        repository.find_by_spot_id

    with pytest.raises(CommandScopeStateException):
        repository.find_by_spot_id(None)  # type: ignore[arg-type]


def test_in_memory_factory_rejects_a_different_transaction_kind() -> None:
    """インメモリproviderと別永続化方式の誤配線は開始時に停止する。"""
    context = CommandContext(DomainEventCollector())

    with pytest.raises(TypeError, match="InMemoryUnitOfWorkTransactionAdapter"):
        _in_memory_factory().create(context, object())  # type: ignore[arg-type]
