from __future__ import annotations

from ai_rpg_world.game_world.domain.declaration.monster import (
    Hostile,
    MonsterAttack,
    MonsterSenses,
    MonsterSpawnDeclaration,
    MonsterSpecDeclaration,
    NeverFlees,
)
from ai_rpg_world.game_world.domain.sound.loudness import Loudness
from ai_rpg_world.game_world.domain.value_object import (
    Count,
    Damage,
    DescriptionText,
    DisplayName,
    HitPoints,
    MonsterSpawnId,
    MonsterSpecId,
    Probability,
    SpotId,
    Ticks,
)


def monster_spec(name: str = "mine_beast", max_hp: int = 60) -> MonsterSpecDeclaration:
    return MonsterSpecDeclaration(
        monster_spec_id=MonsterSpecId(name),
        name=DisplayName(f"{name} の呼び名"),
        description=DescriptionText(f"{name} の様子"),
        max_hp=HitPoints(max_hp, max_hp),
        attack=MonsterAttack(damage=Damage(15), every=Ticks(1)),
        senses=MonsterSenses(sees_in_dark=True, hears_from=Loudness.LOUD),
        temperament=Hostile(),
        flees_below=NeverFlees(),
        gives_up_after=Ticks(4),
        wander_chance=Probability(0.0),
        drops=(),
    )


def monster_spawn(
    name: str, home: str, spec: str = "mine_beast", count: int = 1, territory: tuple[str, ...] | None = None
) -> MonsterSpawnDeclaration:
    return MonsterSpawnDeclaration(
        spawn_id=MonsterSpawnId(name),
        spec=MonsterSpecId(spec),
        count=Count(count),
        home=SpotId(home),
        territory=tuple(SpotId(spot) for spot in territory or (home,)),
    )
