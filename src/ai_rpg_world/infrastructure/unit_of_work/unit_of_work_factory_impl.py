from ai_rpg_world.domain.common.unit_of_work import UnitOfWork
from ai_rpg_world.domain.common.unit_of_work_factory import UnitOfWorkFactory

from .in_memory_unit_of_work import InMemoryUnitOfWork


class InMemoryUnitOfWorkFactory(UnitOfWorkFactory):
    def create(self) -> UnitOfWork:
        return InMemoryUnitOfWork()
