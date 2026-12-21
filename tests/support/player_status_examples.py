"""PlayerStatusAggregate と、それを組む値を、既定値つきで作る。"""

from ai_rpg_world.domain.player.aggregate.player_status_aggregate import PlayerStatusAggregate
from ai_rpg_world.domain.player.value_object.base_stats import BaseStats
from ai_rpg_world.domain.player.value_object.exp_table import ExpTable
from ai_rpg_world.domain.player.value_object.gold import Gold
from ai_rpg_world.domain.player.value_object.growth import Growth
from ai_rpg_world.domain.player.value_object.hp import Hp
from ai_rpg_world.domain.player.value_object.mp import Mp
from ai_rpg_world.domain.player.value_object.player_id import PlayerId
from ai_rpg_world.domain.player.value_object.stamina import Stamina
from ai_rpg_world.domain.player.value_object.stat_growth_factor import StatGrowthFactor


def create_test_base_stats(
    max_hp: int = 100,
    max_mp: int = 50,
    attack: int = 20,
    defense: int = 15,
    speed: int = 10,
    critical_rate: float = 0.05,
    evasion_rate: float = 0.03,
) -> BaseStats:
    """テスト用のBaseStatsを作成"""
    return BaseStats(
        max_hp=max_hp,
        max_mp=max_mp,
        attack=attack,
        defense=defense,
        speed=speed,
        critical_rate=critical_rate,
        evasion_rate=evasion_rate,
    )


def create_test_stat_growth_factor(
    hp_factor: float = 0.1,
    mp_factor: float = 0.1,
    attack_factor: float = 0.1,
    defense_factor: float = 0.1,
    speed_factor: float = 0.1,
    critical_rate_factor: float = 0.01,
    evasion_rate_factor: float = 0.01,
) -> StatGrowthFactor:
    """テスト用のStatGrowthFactorを作成"""
    return StatGrowthFactor(
        hp_factor=hp_factor,
        mp_factor=mp_factor,
        attack_factor=attack_factor,
        defense_factor=defense_factor,
        speed_factor=speed_factor,
        critical_rate_factor=critical_rate_factor,
        evasion_rate_factor=evasion_rate_factor,
    )


def create_test_exp_table() -> ExpTable:
    """テスト用のExpTableを作成"""
    # base_exp=50, exponent=1.5, level_offset=0.0
    # これによりレベル2: 50*(1^1.5)=50, レベル3: 50*(2^1.5)=50*2.828=141, レベル4: 50*(3^1.5)=50*5.196=259, レベル5: 50*(4^1.5)=50*8=400
    return ExpTable(base_exp=50.0, exponent=1.5, level_offset=0.0)


def create_test_growth(level: int = 1, total_exp: int = 0) -> Growth:
    """テスト用のGrowthを作成"""
    exp_table = create_test_exp_table()
    return Growth(level=level, total_exp=total_exp, exp_table=exp_table)


def create_test_status_aggregate(
    player_id: int = 1,
    base_stats: BaseStats = None,
    stat_growth_factor: StatGrowthFactor = None,
    growth: Growth = None,
    gold: int = 100,
    hp: int = 100,
    mp: int = 50,
    stamina: int = 100,
    is_down: bool = False,
    current_spot_id=None,
) -> PlayerStatusAggregate:
    """テスト用のPlayerStatusAggregateを作成"""
    if base_stats is None:
        base_stats = create_test_base_stats()
    if stat_growth_factor is None:
        stat_growth_factor = create_test_stat_growth_factor()
    if growth is None:
        growth = create_test_growth()

    exp_table = create_test_exp_table()

    return PlayerStatusAggregate(
        player_id=PlayerId(player_id),
        base_stats=base_stats,
        stat_growth_factor=stat_growth_factor,
        exp_table=exp_table,
        growth=growth,
        gold=Gold.create(gold),
        hp=Hp.create(hp, base_stats.max_hp),
        mp=Mp.create(mp, base_stats.max_mp),
        stamina=Stamina.create(stamina, stamina),  # max_stamina = stamina
        is_down=is_down,
        current_spot_id=current_spot_id,
    )
