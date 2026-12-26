from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.action.action_attempt import DoesNotUseBody
from ai_rpg_world.game_world.domain.action.common_rule_refusal import CommonRuleRefusalKind
from ai_rpg_world.game_world.domain.action.offered_action import ActionChoiceKind
from ai_rpg_world.game_world.domain.declaration.belongings_texts import BelongingsTexts
from ai_rpg_world.game_world.domain.declaration.body_tiers import HitPointsTier, HitPointsTiers, NeedTier, NeedTiers
from ai_rpg_world.game_world.domain.declaration.briefing_headings import BriefingHeadings
from ai_rpg_world.game_world.domain.declaration.character import (
    CharacterDeclaration,
    GroupDeclaration,
    GroupingDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.character.character_declaration import UsesWorldDefault
from ai_rpg_world.game_world.domain.declaration.choice_descriptions import ChoiceDescriptions
from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
from ai_rpg_world.game_world.domain.declaration.group_decision_texts import GroupDecisionTexts
from ai_rpg_world.game_world.domain.declaration.monster import (
    MonsterDoingTexts,
    MonsterHealthTexts,
    MonsterHealthTier,
    MonsterSpawnDeclaration,
    MonsterSpecDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.name_learning_texts import NameLearningTexts
from ai_rpg_world.game_world.domain.declaration.no_announcement import NoAnnouncement
from ai_rpg_world.game_world.domain.declaration.object_and_item import (
    ItemSpecDeclaration,
    Lasts,
    LastsIndefinitely,
    LeftToLastTexts,
    LeftToLastTier,
    NotALightSource,
    ObjectAppearance,
    ObjectDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.progress import (
    AllActionsAllowed,
    FlagDeclaration,
    GroupDecisionDeclaration,
    OutcomeDeclaration,
    WorldStageDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.progress.no_world_stages import NoWorldStages
from ai_rpg_world.game_world.domain.declaration.refusal_texts import RefusalTexts
from ai_rpg_world.game_world.domain.declaration.search_texts import SearchTexts
from ai_rpg_world.game_world.domain.declaration.spot import (
    NoAmbientSound,
    NoCapacity,
    NoPassageDescription,
    NoSmell,
    PassageDeclaration,
    SpotAtmosphere,
    SpotDeclaration,
    SpotSectionDeclaration,
    Temperature,
)
from ai_rpg_world.game_world.domain.declaration.status_effect_declaration import StatusEffectDeclaration
from ai_rpg_world.game_world.domain.declaration.surroundings_texts import SceneTexts, SurroundingsTexts
from ai_rpg_world.game_world.domain.declaration.time_and_weather import (
    ClockWording,
    DayNightDeclaration,
    DayPhaseDeclaration,
    DayPhaseName,
    NextWeatherOdds,
    NoDayNight,
    NoWeather,
    TimeOfDay,
    WeatherDeclaration,
    WeatherTransitions,
    WeightedWeather,
)
from ai_rpg_world.game_world.domain.declaration.time_and_weather.everyone_awake import EveryoneAwake
from ai_rpg_world.game_world.domain.declaration.time_and_weather.weather_type import WeatherType
from ai_rpg_world.game_world.domain.declaration.verb import (
    BuiltInActionPerceptions,
    DefaultDuration,
    DiscoverableDeclaration,
    DistantViewsDeclaration,
    EndingDeclaration,
    GroupDecisionRulesDeclaration,
    HappeningDeclaration,
    InteractionDeclaration,
    ItemInteractionDeclaration,
    ItemUseDeclaration,
    ObjectInteractionDeclaration,
    ObjectLooksDeclaration,
    PassageTraversalDeclaration,
    ReactionDeclaration,
    SectionAccessDeclaration,
    WorldStageEffectsDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.verb.action_texts import ActionTextKey, ActionTexts
from ai_rpg_world.game_world.domain.declaration.verb.interaction_texts import InteractionTextKey, InteractionTexts
from ai_rpg_world.game_world.domain.declaration.verb.item_name_joiner import ItemNameJoiner
from ai_rpg_world.game_world.domain.declaration.verb.monster_perceptions import MonsterPerceptions
from ai_rpg_world.game_world.domain.declaration.verb.person_perceptions import PersonPerceptions
from ai_rpg_world.game_world.domain.declaration.working_memory_texts import WorkingMemoryTexts
from ai_rpg_world.game_world.domain.declaration.world_design import WorldDesign
from ai_rpg_world.game_world.domain.declaration.world_introduction import WorldIntroduction
from ai_rpg_world.game_world.domain.declaration.world_map import WorldMapWording
from ai_rpg_world.game_world.domain.declaration.world_words import WorldWords
from ai_rpg_world.game_world.domain.design_flaw import DesignFlaw
from ai_rpg_world.game_world.domain.exception.world_design_exception import WorldDesignFlawsException
from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.perception.salience import Notable
from ai_rpg_world.game_world.domain.rules.action_kind import ActionKind
from ai_rpg_world.game_world.domain.rules.world_rules import WorldRules
from ai_rpg_world.game_world.domain.value_object import (
    DescriptionText,
    DisplayName,
    GroupDecisionId,
    ItemSpecId,
    ObjectId,
    PassageId,
    PersonId,
    Rate,
    SpotId,
    SpotSectionId,
    Ticks,
    WorldStageId,
)
from ai_rpg_world.game_world.domain.value_object.hands_needed import HandsNeeded
from tests.game_world.support.declarations_for_tests import OPEN as OPEN_STATE
from tests.game_world.support.declarations_for_tests import open_passage_states
from tests.game_world.support.verb_declarations_for_tests import lever_pulled_quietly, seen_clearly_only
from tests.game_world.support.verb_parts_for_tests import AlwaysHolds
from tests.game_world.support.world_rules_for_tests import world_rules_for_tests

_KINDS_PERCEIVED_OUTSIDE_BY_KIND = frozenset(
    {
        ActionKind.INTERACT_WITH_OBJECT,
        ActionKind.INTERACT_WITH_CARRIED_ITEM,
        ActionKind.INTERACT_WITH_PERSON,
        ActionKind.ENTER_SECTION,
        ActionKind.LEAVE_SECTION,
        ActionKind.SPEAK,
    }
)


def spot(name: str) -> SpotDeclaration:
    return SpotDeclaration(
        spot_id=SpotId(name),
        name=DisplayName(name),
        description=DescriptionText(f"{name} の様子"),
        atmosphere=SpotAtmosphere(
            lighting=Lighting.BRIGHT,
            outdoor=False,
            temperature=Temperature.NORMAL,
            ambient_sound=NoAmbientSound(),
            smell=NoSmell(),
        ),
    )


def passage(
    name: str,
    ends: tuple[str, str],
    travel_ticks: int = 1,
    two_way: bool = True,
    description: DescriptionText | NoPassageDescription = NoPassageDescription(),
) -> PassageDeclaration:
    return PassageDeclaration(
        passage_id=PassageId(name),
        name=DisplayName(f"{name} の通路"),
        description=description,
        ends=(SpotId(ends[0]), SpotId(ends[1])),
        two_way=two_way,
        travel_ticks=Ticks(travel_ticks),
        states=open_passage_states(),
        initial_state=OPEN_STATE,
        hidden_until_revealed=False,
    )


def section(name: str, at_spot: str) -> SpotSectionDeclaration:
    return SpotSectionDeclaration(
        section_id=SpotSectionId(name),
        spot_id=SpotId(at_spot),
        name=DisplayName(name),
        capacity=NoCapacity(),
        reachable_objects=(),
    )


def obj(name: str, at_spot: str) -> ObjectDeclaration:
    return ObjectDeclaration(
        object_id=ObjectId(name),
        spot_id=SpotId(at_spot),
        name=DisplayName(name),
        description=DescriptionText(f"{name} の見た目"),
        appearance=ObjectAppearance(seen_in_dark=False, hidden_until_revealed=False),
        state_keys=(),
    )


LEFT_TO_LAST_TEXTS = LeftToLastTexts(
    (
        LeftToLastTier(Rate(0.66), DisplayName("まだ十分に燃えている")),
        LeftToLastTier(Rate(0.33), DisplayName("半分ほど")),
        LeftToLastTier(Rate(0.0), DisplayName("残りわずか")),
    )
)


CLEAR_TURNS_CLOUDY_ONE_IN_FOUR = WeatherTransitions(
    odds=(
        NextWeatherOdds(
            current=WeatherType.CLEAR,
            candidates=(WeightedWeather(WeatherType.CLEAR, 3), WeightedWeather(WeatherType.CLOUDY, 1)),
        ),
    )
)


def lasting(ticks: int, ended_text: str) -> Lasts:
    return Lasts(ticks=Ticks(ticks), ended_text=DescriptionText(ended_text), left_texts=LEFT_TO_LAST_TEXTS)


def item_spec(name: str) -> ItemSpecDeclaration:
    return ItemSpecDeclaration(
        item_spec_id=ItemSpecId(name),
        name=DisplayName(name),
        description=DescriptionText(f"{name} の見た目"),
        state_keys=(),
        lights_up=NotALightSource(),
        hands_needed=HandsNeeded(1),
        lasts=LastsIndefinitely(),
    )


def group_decision(name: str) -> GroupDecisionDeclaration:
    return GroupDecisionDeclaration(
        decision_id=GroupDecisionId(name), name=DisplayName(name), abstain_allowed=True, reveals_ballots=False
    )


def world_stage(name: str) -> WorldStageDeclaration:
    return WorldStageDeclaration(
        stage_id=WorldStageId(name),
        allowed_actions=AllActionsAllowed(),
    )


def access_to(declared_section: SpotSectionDeclaration) -> SectionAccessDeclaration:
    return SectionAccessDeclaration(
        section=declared_section,
        enter_label=DisplayName("乗り込む"),
        leave_label=DisplayName("降りる"),
        enter_text=TextWithUnassignedPeople("乗り込んだ。"),
        leave_text=TextWithUnassignedPeople("降りた。"),
        exertion=DoesNotUseBody(),
        duration=DefaultDuration(),
        entry_condition=AlwaysHolds(),
        perceived_as=lever_pulled_quietly(),
    )


def character(name: str, spawn_spot: str) -> CharacterDeclaration:
    return CharacterDeclaration(
        person_id=PersonId(name),
        appearance=DescriptionText(f"{name} の見た目"),
        spawn_spot=SpotId(spawn_spot),
        initial_items=(),
        initial_held=(),
        initial_groups=(),
        knows_at_start=(),
        max_hp=UsesWorldDefault(),
        pack_capacity=UsesWorldDefault(),
    )


def nouns(
    flags: Iterable[FlagDeclaration] = (),
    spots: Iterable[SpotDeclaration] = (),
    passages: Iterable[PassageDeclaration] = (),
    objects: Iterable[ObjectDeclaration] = (),
    item_specs: Iterable[ItemSpecDeclaration] = (),
    groupings: Iterable[GroupingDeclaration] = (),
    groups: Iterable[GroupDeclaration] = (),
    characters: Iterable[CharacterDeclaration] = (),
    world_stages: Iterable[WorldStageDeclaration] = (),
    group_decisions: Iterable[GroupDecisionDeclaration] = (),
    sections: Iterable[SpotSectionDeclaration] = (),
    outcomes: Iterable[OutcomeDeclaration] = (),
    monster_specs: Iterable[MonsterSpecDeclaration] = (),
    monster_spawns: Iterable[MonsterSpawnDeclaration] = (),
    status_effects: Iterable[StatusEffectDeclaration] = (),
) -> DeclaredNouns:
    return DeclaredNouns(
        flags=flags,
        spots=spots,
        passages=passages,
        objects=objects,
        item_specs=item_specs,
        groupings=groupings,
        groups=groups,
        characters=characters,
        world_stages=world_stages,
        group_decisions=group_decisions,
        sections=sections,
        outcomes=outcomes,
        monster_specs=monster_specs,
        monster_spawns=monster_spawns,
        status_effects=status_effects,
    )


def refusal_texts() -> RefusalTexts:
    return RefusalTexts(
        common_rules={
            kind: TextWithUnassignedPeople(f"{kind.name} のためできない。") for kind in CommonRuleRefusalKind
        },
        world_state={},
        hidden=TextWithUnassignedPeople("今はできない。"),
        unlisted=TextWithUnassignedPeople("うまくいかなかった。"),
    )


def action_texts() -> ActionTexts:
    """要約は「{行の書き方}した」、断られたときの要約は「{行の書き方}しようとした」、していることの文は「{行の書き方}している」に、その行で書ける名前を (人も含めて) 並べた文にする。"""

    def names(key: ActionTextKey, nameable: frozenset[str]) -> str:
        return "".join(f" {{{name}}}" for name in sorted(nameable - {"actor"}))

    return ActionTexts(
        summaries={
            key: TextWithUnassignedPeople(f"{key.written_as}した{names(key, key.nameable)}") for key in ActionTextKey
        },
        refused_summaries={
            key: TextWithUnassignedPeople(f"{key.written_as}しようとした{names(key, key.nameable_when_refused)}")
            for key in ActionTextKey
        },
        ongoing={
            key: TextWithUnassignedPeople(f"{key.written_as}している{names(key, key.nameable)}")
            for key in ActionTextKey
        },
    )


def interaction_texts() -> InteractionTexts:
    """選んだ操作の文は「{行の書き方}した」、していることの文は「{行の書き方}している」に、その行で書ける名前を (人も含めて) 並べた文にする。"""

    def names(key: InteractionTextKey) -> str:
        return "".join(f" {{{name}}}" for name in sorted(key.nameable - {"actor"}))

    return InteractionTexts(
        chosen={key: TextWithUnassignedPeople(f"{key.written_as}した{names(key)}") for key in InteractionTextKey},
        ongoing={key: TextWithUnassignedPeople(f"{key.written_as}している{names(key)}") for key in InteractionTextKey},
    )


def built_in_action_perceptions(without: Iterable[ActionKind] = ()) -> BuiltInActionPerceptions:
    kinds = frozenset(ActionKind) - _KINDS_PERCEIVED_OUTSIDE_BY_KIND - frozenset(without)
    return BuiltInActionPerceptions(
        by_kind={kind: lever_pulled_quietly() for kind in kinds},
        whisper=lever_pulled_quietly(),
        ordinary_voice=lever_pulled_quietly(),
        shout=lever_pulled_quietly(),
        ordinary_voice_toward=lever_pulled_quietly(),
        shout_toward=lever_pulled_quietly(),
        arrival=lever_pulled_quietly(),
        introduction_with_words=lever_pulled_quietly(),
        arrival_known_to_arriver=TextWithUnassignedPeople("「{destination}」に着いた。"),
        item_joiner=ItemNameJoiner("と"),
    )


def world_words() -> WorldWords:
    return WorldWords(
        lighting={
            Lighting.BRIGHT: "明るい",
            Lighting.DUSKY: "薄暗い",
            Lighting.DARK: "暗い",
            Lighting.PITCH_DARK: "真っ暗",
        },
        temperature={
            Temperature.FREEZING: "凍える寒さ",
            Temperature.COLD: "寒い",
            Temperature.NORMAL: "過ごしやすい",
            Temperature.WARM: "暖かい",
            Temperature.HOT: "暑い",
        },
        weather={weather: weather.name.lower() for weather in WeatherType},
    )


def belongings_texts() -> BelongingsTexts:
    return BelongingsTexts(received=TextWithUnassignedPeople("{item}を入手した。"))


def group_decision_texts() -> GroupDecisionTexts:
    return GroupDecisionTexts(
        ballot_cast=TextWithUnassignedPeople("まだ {remaining} 人が投票していない。"),
        choice_withdrawn=TextWithUnassignedPeople(
            "{choice}は投票の候補から外れた。{choice}に入れた票は戻り、もう一度投票できる。"
        ),
        votes_for=TextWithUnassignedPeople("{choice} {count} 票"),
        abstentions=TextWithUnassignedPeople("棄権 {count} 票"),
        no_ballots=TextWithUnassignedPeople("票は 1 つも入らなかった"),
        ballot=TextWithUnassignedPeople("{voter}→{choice}"),
        abstainers=TextWithUnassignedPeople("{voters}は棄権"),
        breakdown=TextWithUnassignedPeople("{ballots}。"),
        separator="、",
        name_separator="・",
    )


def search_texts() -> SearchTexts:
    return SearchTexts(nothing_found=TextWithUnassignedPeople("辺りを探したが、何も見つからなかった。"))


def name_learning_texts() -> NameLearningTexts:
    return NameLearningTexts(learned=TextWithUnassignedPeople("{person}は、{name}というらしい。"))


def clock_wording() -> ClockWording:
    return ClockWording(day="Day {day}", late_night="深夜 ", late_night_before_hour=6, turn="{turn} ターン目")


def choice_descriptions() -> ChoiceDescriptions:
    return ChoiceDescriptions(
        by_choice={
            kind.choice_name: (
                "{revive_percent}% で戻り、{death_after} で死ぬ。"
                if kind is ActionChoiceKind.TEND_TO_PLAYER
                else f"{kind.label}。"
            )
            for kind in ActionChoiceKind
        },
        tend_without_tending="介抱はできない。",
        duration_hours="{hours} 時間ほど",
        duration_minutes="{minutes} 分ほど",
        duration_turns="{turns} ターンぶんほど",
        listing_note="※ 行き先などは場面の文字をそのまま書く。",
        not_yet_note="まだできない",
    )


def working_memory_texts() -> WorkingMemoryTexts:
    return WorkingMemoryTexts(
        recent_events_preamble="観測と、あなた自身の行動が時系列に並びます。", closing="行動を 1 つ選んでください。"
    )


def world_map_wording() -> WorldMapWording:
    return WorldMapWording(
        place="  {spot} ({lighting}) → {exits}",
        place_without_exits="  {spot} ({lighting}) — 行き来できる先は無い",
        exit="{spot} まで {time}",
        joiner=" / ",
        minutes="{minutes} 分",
        turns="{turns} ターンぶん",
        lighting={
            Lighting.BRIGHT: "明るい",
            Lighting.DUSKY: "薄暗い",
            Lighting.DARK: "暗い",
            Lighting.PITCH_DARK: "真っ暗",
        },
        outdoor_lighting="昼は{lighting}",
    )


def surroundings_texts() -> SurroundingsTexts:
    return SurroundingsTexts(
        people_here=TextWithUnassignedPeople("ここには{people}がいる。"),
        down_here=TextWithUnassignedPeople("{people}が倒れている。"),
        dead_here=TextWithUnassignedPeople("{people}が倒れたまま、息をしていない。"),
        joiner="、",
        waking=TextWithUnassignedPeople("目が覚めた。"),
        scene=scene_texts(),
    )


def scene_texts() -> SceneTexts:
    return SceneTexts(
        heading=DisplayName("現在地と周囲"),
        description="  {description}",
        atmosphere="雰囲気: {parts}",
        lighting="明るさ: {lighting}",
        sound="音: {sound}",
        temperature="気温: {temperature}",
        smell="匂い: {smell}",
        atmosphere_joiner=" / ",
        weather="天候: {weather}（屋外）",
        clock="現在時刻: {time}",
        day_phase="時刻帯: {phase}",
        dark_day_phase="時刻帯: {phase} (暗い)",
        destinations="接続先:",
        destination='  - "{passage}" → "{spot}"（{status}）',
        destination_description=" — {description}",
        passable="通行可",
        impassable="通行不可 — {state}",
        distant_views="遠くに見えるもの:",
        distant_view="  - {view}",
        seen_beyond="  {spot}に、{people}の姿が見える",
        seen_beyond_with_fallen="  {spot}に、{people}の姿と、倒れている{fallen}が見える",
        fallen_seen_beyond="  {spot}に、倒れている{fallen}が見える",
        names_joiner_for_two="と",
        names_joiner="、",
        shapes_beyond="  {spot}の薄暗がりに、人影が {count} つ見える",
        shapes_beyond_with_fallen="  {spot}の薄暗がりに、人影が {count} つ、倒れた人影が {fallen} つ見える",
        fallen_shapes_beyond="  {spot}の薄暗がりに、倒れた人影が {fallen} つ見える",
        objects="オブジェクト:",
        object='  - "{object}" ({look}) — {description}',
        object_without_look='  - "{object}" — {description}',
        no_objects="オブジェクト: (ここには何も無い)",
        no_objects_in_dark="オブジェクト: (暗くて何も見えない。灯りが要る)",
        objects_in_dark="  (暗い。灯りがなければ、見えるのはこれだけ)",
        monsters="同じ場所にいる生き物:",
        monster='  - "{monster}" ({health}、{doing}) — {description}',
        monster_dead='  - "{monster}" (死んでいる) — {description}',
        monster_in_the_dark="  - 暗がりに何かがいる",
        people="同じ場所にいるプレイヤー:",
        no_people="同じ場所にいるプレイヤー: (他のプレイヤーはこのスポットにいない)",
        person='  - "{person}"{condition}{carried}',
        person_looks=" ({looks})",
        person_down=" (倒れて動かない)",
        person_dead=" (死亡している)",
        carried=" 持ち物: {items}",
        carrying_nothing=" 持ち物: なし",
        carried_joiner="、",
        belongings="所持アイテム:",
        belonging='  - "{item}"{count}{description}{notes}',
        belonging_count=" x{count}",
        belonging_description=" — {description}",
        belonging_notes=" ({notes})",
        belonging_notes_joiner="、",
        belonging_held="手に持っている",
        body="身体の状態:",
        hit_points="  HP: {tier}（{current}/{maximum}）{change}",
        hunger="  空腹: {tier}（{amount}/{limit}）{change}",
        fatigue="  疲労: {tier}（{amount}/{limit}）{change}",
        body_change="、前回 {change}",
        fatigue_felt="  → {feel}",
        status_effect="  {name}: {feels}",
        doing="  いましていること: {doing}{until}",
        doing_until=" ({time} ごろまで)",
        own_ballots="あなたの票:",
        own_vote='  {decision}: "{choice}" に入れた。入れ直しはできない。',
        own_abstention="  {decision}: 棄権した。入れ直しはできない。",
        need_tiers=NeedTiers(
            tuple(
                NeedTier(percent, DisplayName(name))
                for percent, name in ((0, "問題なし"), (20, "少し"), (40, "やや感じる"), (60, "高い"), (80, "危険"))
            )
        ),
        hit_points_tiers=HitPointsTiers(
            tuple(
                HitPointsTier(percent, DisplayName(name))
                for percent, name in ((15, "瀕死"), (35, "危険"), (60, "消耗"), (100, "良好"))
            )
        ),
        ground_items=DisplayName("落ちている品物:"),
        count_mark=DisplayName("×"),
        pitch_dark=DisplayName("真っ暗で、何も見えない。"),
    )


def introduction() -> WorldIntroduction:
    return WorldIntroduction(
        title=DisplayName("廃坑の村"),
        text=DescriptionText("山あいの廃坑の村で目を覚ました。"),
        premises=DescriptionText("昇降機は一度しか動かない。"),
        shows_world_map=False,
    )


def briefing_headings() -> BriefingHeadings:
    return BriefingHeadings(
        premises="世界の前提",
        title="- 舞台のタイトル: {title}",
        overview="- 概要: {text}",
        world_map="【この場所の造り】",
        deadline="- 行動の制限: 行動の総量には限りがある。",
        rules="この世界の決まり",
        rule_lines=("- ラベルは表示されたものだけを使う。",),
        victory_rule="- 勝利条件は【現在の目的】に記される。",
        no_victory_rule="- この世界に固定された勝敗はない。",
    )


def half_hour_ticks_from_midnight() -> DayNightDeclaration:
    return DayNightDeclaration(
        ticks_per_day=Ticks(48),
        starts_at=TimeOfDay(0),
        phases=(
            DayPhaseDeclaration(
                name=DayPhaseName("昼"),
                display_name=DisplayName("昼"),
                begins_at=TimeOfDay(0),
                dark=False,
                announcement=NoAnnouncement(),
                audience=EveryoneAwake(),
            ),
        ),
    )


def compose_world(
    nouns_: DeclaredNouns | None = None,
    object_interactions: Iterable[ObjectInteractionDeclaration] = (),
    item_interactions: Iterable[ItemInteractionDeclaration] = (),
    item_uses: Iterable[ItemUseDeclaration] = (),
    section_accesses: Iterable[SectionAccessDeclaration] = (),
    passage_traversals: Iterable[PassageTraversalDeclaration] = (),
    world_stage_effects: Iterable[WorldStageEffectsDeclaration] = (),
    object_looks: Iterable[ObjectLooksDeclaration] = (),
    group_decision_rules: Iterable[GroupDecisionRulesDeclaration] = (),
    happenings: Iterable[HappeningDeclaration] = (),
    reactions: Iterable[ReactionDeclaration] = (),
    discoverables: Iterable[DiscoverableDeclaration] = (),
    person_interactions: Iterable[InteractionDeclaration] = (),
    ending: EndingDeclaration | None = None,
    world_rules: WorldRules | None = None,
    refusal_texts_: RefusalTexts | None = None,
    built_in_action_perceptions_: BuiltInActionPerceptions | None = None,
    weather: WeatherDeclaration | NoWeather = NoWeather(),
    day_night: DayNightDeclaration | NoDayNight = NoDayNight(),
    initial_stage: WorldStageDeclaration | NoWorldStages = NoWorldStages(),
    introduction_: WorldIntroduction | None = None,
    distant_views: Iterable[DistantViewsDeclaration] = (),
) -> WorldDesign:
    return WorldDesign.compose(
        nouns=nouns_ if nouns_ is not None else nouns(),
        object_interactions=object_interactions,
        item_interactions=item_interactions,
        item_uses=item_uses,
        section_accesses=section_accesses,
        passage_traversals=passage_traversals,
        world_stage_effects=world_stage_effects,
        object_looks=object_looks,
        group_decision_rules=group_decision_rules,
        happenings=happenings,
        reactions=reactions,
        discoverables=discoverables,
        person_interactions=person_interactions,
        ending=ending if ending is not None else EndingDeclaration(ends_when=AlwaysHolds()),
        world_rules=world_rules if world_rules is not None else world_rules_for_tests(),
        refusal_texts=refusal_texts_ if refusal_texts_ is not None else refusal_texts(),
        built_in_action_perceptions=(
            built_in_action_perceptions_
            if built_in_action_perceptions_ is not None
            else built_in_action_perceptions(without=(ActionKind.TEND,))
        ),
        action_texts=action_texts(),
        interaction_texts=interaction_texts(),
        surroundings_texts=surroundings_texts(),
        clock_wording=clock_wording(),
        belongings_texts=belongings_texts(),
        group_decision_texts=group_decision_texts(),
        search_texts=search_texts(),
        name_learning_texts=name_learning_texts(),
        world_map_wording=world_map_wording(),
        choice_descriptions=choice_descriptions(),
        working_memory_texts=working_memory_texts(),
        world_words=world_words(),
        weather=weather,
        day_night=day_night,
        initial_stage=initial_stage,
        introduction=introduction_ if introduction_ is not None else introduction(),
        briefing_headings=briefing_headings(),
        monster_health=monster_health_texts(),
        monster_doing=monster_doing_texts(),
        monster_perceptions=monster_perceptions(),
        person_perceptions=person_perceptions(),
        distant_views=distant_views,
    )


def monster_health_texts() -> MonsterHealthTexts:
    return MonsterHealthTexts(
        (
            MonsterHealthTier(Rate(0.7), DescriptionText("健康")),
            MonsterHealthTier(Rate(0.3), DescriptionText("傷を負っている")),
            MonsterHealthTier(Rate(0.0), DescriptionText("瀕死")),
        )
    )


def monster_perceptions() -> MonsterPerceptions:
    return MonsterPerceptions(
        appeared=replace(lever_pulled_quietly(), witness=seen_clearly_only("{monster}が{origin}から現れた。")),
        left=replace(lever_pulled_quietly(), witness=seen_clearly_only("{monster}が{destination}へ去った。")),
        attacked=replace(
            lever_pulled_quietly(),
            witness=seen_clearly_only("{monster}が{target}を襲った。"),
            target=seen_clearly_only("{monster}に襲われた。"),
        ),
        fled=replace(lever_pulled_quietly(), witness=seen_clearly_only("{monster}が逃げた。")),
        died=replace(lever_pulled_quietly(), witness=seen_clearly_only("{monster}が倒れた。")),
        emerged=replace(lever_pulled_quietly(), witness=seen_clearly_only("{monster}が湧いた。")),
        vanished=replace(lever_pulled_quietly(), witness=seen_clearly_only("{monster}が消えた。")),
    )


def person_perceptions() -> PersonPerceptions:
    return PersonPerceptions(
        fell=replace(
            lever_pulled_quietly(),
            witness=replace(
                seen_clearly_only("{actor}が倒れ、動かなくなった。"),
                dim=TextWithUnassignedPeople("暗がりで、誰かが倒れた。"),
            ),
            salience=Notable(),
        ),
        died=replace(
            lever_pulled_quietly(),
            witness=replace(
                seen_clearly_only("倒れていた{actor}が、息を引き取った。"),
                dim=TextWithUnassignedPeople("暗がりで、倒れていた人影が息をしなくなった。"),
            ),
            salience=Notable(),
        ),
        died_on_the_spot=replace(
            lever_pulled_quietly(),
            witness=replace(
                seen_clearly_only("{actor}が倒れ、そのまま息絶えた。"),
                dim=TextWithUnassignedPeople("暗がりで、誰かが倒れ、息をしなくなった。"),
            ),
            salience=Notable(),
        ),
        fell_on_the_way=replace(
            lever_pulled_quietly(),
            witness=replace(
                seen_clearly_only("「{destination}」へ向かう途中の{actor}が倒れ、動かなくなった。"),
                dim=TextWithUnassignedPeople("暗がりで、誰かが倒れた。"),
            ),
            salience=Notable(),
        ),
        died_on_the_way=replace(
            lever_pulled_quietly(),
            witness=replace(
                seen_clearly_only("「{destination}」へ向かう途中の{actor}が倒れ、そのまま息絶えた。"),
                dim=TextWithUnassignedPeople("暗がりで、誰かが倒れ、息をしなくなった。"),
            ),
            salience=Notable(),
        ),
        own_death_after_falling=TextWithUnassignedPeople("あなたは倒れて動けないまま、息を引き取った。"),
        own_death_on_the_spot=TextWithUnassignedPeople("あなたはその場で息絶えた。"),
    )


def monster_doing_texts() -> MonsterDoingTexts:
    return MonsterDoingTexts(
        resting=DescriptionText("眠っている"),
        investigating=DescriptionText("辺りを嗅ぎ回っている"),
        chasing=DescriptionText("こちらを睨んでいる"),
        searching=DescriptionText("何かを探している"),
        returning=DescriptionText("去ろうとしている"),
        fleeing=DescriptionText("逃げようとしている"),
    )


def flaws_of_composing(**declarations: object) -> tuple[DesignFlaw, ...]:
    with pytest.raises(WorldDesignFlawsException) as raised:
        compose_world(**declarations)  # type: ignore[arg-type]
    return raised.value.flaws
