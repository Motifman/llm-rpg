from __future__ import annotations

from dataclasses import replace

import pytest

from ai_rpg_world.game_world.domain.condition.condition import NoText
from ai_rpg_world.game_world.domain.condition.people_selection import PeopleSelection
from ai_rpg_world.game_world.domain.condition.person_conditions import IsAliveCondition
from ai_rpg_world.game_world.domain.condition.subject import EachPerson, Target
from ai_rpg_world.game_world.domain.declaration.object_and_item import (
    FlagStateKind,
    FlagValue,
    ObjectStateKeyDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.progress import FlagDeclaration
from ai_rpg_world.game_world.domain.declaration.spot import NoSmell, Unchanged
from ai_rpg_world.game_world.domain.declaration.verb import Silent
from ai_rpg_world.game_world.domain.declaration.verb.seen_arriving import SeenArriving
from ai_rpg_world.game_world.domain.declaration.verb.sound_declaration import SoundDeclaration
from ai_rpg_world.game_world.domain.design_flaw import DesignLocation
from ai_rpg_world.game_world.domain.effect.body_effects import KillEffect
from ai_rpg_world.game_world.domain.effect.combined_effects import NoEffect, SequenceEffect
from ai_rpg_world.game_world.domain.effect.flag_effects import RaiseFlagEffect
from ai_rpg_world.game_world.domain.effect.group_decision_start_notice import (
    Gathering,
    GroupDecisionStartNotice,
    NoAnnouncementWithoutCaller,
)
from ai_rpg_world.game_world.domain.effect.spot_and_passage_effects import ChangeAtmosphereEffect
from ai_rpg_world.game_world.domain.effect.status_effect_effects import AddStatusEffectEffect
from ai_rpg_world.game_world.domain.effect.whereabouts_effects import TeleportEffect
from ai_rpg_world.game_world.domain.effect.world_progress_effects import StartGroupDecisionEffect
from ai_rpg_world.game_world.domain.lighting import Lighting
from ai_rpg_world.game_world.domain.people import TextWithUnassignedPeople
from ai_rpg_world.game_world.domain.sound.loudness import Loudness
from ai_rpg_world.game_world.domain.value_object import FlagId, ObjectId, StateKeyId, Ticks
from ai_rpg_world.game_world.domain.whereabouts import NotSeenArriving
from ai_rpg_world.game_world.infrastructure.scenario.condition_reader import ConditionReader
from ai_rpg_world.game_world.infrastructure.scenario.declared_names import DeclaredNames
from ai_rpg_world.game_world.infrastructure.scenario.effect_reader import EffectReader
from ai_rpg_world.game_world.infrastructure.scenario.perception_reader import PerceptionReader
from ai_rpg_world.game_world.infrastructure.scenario.scenario_defaults import ScenarioDefaults
from ai_rpg_world.game_world.infrastructure.scenario.scenario_layout import YamlPath
from ai_rpg_world.game_world.infrastructure.scenario.scenario_origins import ScenarioOrigins
from ai_rpg_world.game_world.infrastructure.scenario.yaml_document import read_yaml_document
from ai_rpg_world.game_world.infrastructure.scenario.yaml_node import Unreadable, YamlNode
from tests.game_world.support.status_effects_for_tests import status_effect_declaration
from tests.game_world.support.world_design_for_tests import group_decision, item_spec, nouns, obj, spot

BELL = FlagDeclaration(FlagId("bell_rang"), initially_raised=False)
EXILE = group_decision("exile")
BELL_TOWER = replace(
    obj("bell_tower", "hall"),
    state_keys=(
        ObjectStateKeyDeclaration(ObjectId("bell_tower"), StateKeyId("cracked"), FlagStateKind(), FlagValue(False)),
    ),
)
VENOM = status_effect_declaration("venom")
NOUNS = nouns(
    flags=(BELL,),
    spots=(spot("hall"),),
    objects=(BELL_TOWER,),
    item_specs=(item_spec("coin"),),
    group_decisions=(EXILE,),
    status_effects=(VENOM,),
)
AT = YamlPath.root() / "happenings" / "dusk" / "effect"
EVERYONE_ALIVE = PeopleSelection(where=IsAliveCondition(who=EachPerson(), failure_text=NoText()))
DECLARED_START = GroupDecisionStartNotice(
    announcement=TextWithUnassignedPeople("{called_by}が皆を呼んだ。"),
    announcement_without_caller=TextWithUnassignedPeople("鐘が鳴り、皆が集まった。"),
)


def _reader(declared: GroupDecisionStartNotice = DECLARED_START) -> EffectReader:
    names = DeclaredNames(NOUNS, frozenset(), ScenarioOrigins())
    conditions = ConditionReader(names)

    def group_decision_start(decision: YamlNode) -> tuple[PeopleSelection, PeopleSelection, GroupDecisionStartNotice]:
        assert decision.value == "exile"
        return EVERYONE_ALIVE, EVERYONE_ALIVE, declared

    defaults = ScenarioDefaults(
        YamlNode(
            read_yaml_document(
                "perception: { seen_in_dark: false, on_failure: null, salience: notable }\n"
                "sight_texts: { dim: null, unseen_actor: null, noticed_later: null }\n"
            ).value,
            YamlPath.root() / "defaults",
        )
    )
    perception_defaults = YamlNode(
        read_yaml_document("sound: { loudness: normal, clear: 物音がした。, muffled: かすかな物音がした。 }").value,
        YamlPath.root() / "perception_defaults",
    )
    perceptions = PerceptionReader(defaults, perception_defaults, names, conditions, [], ScenarioOrigins())
    return EffectReader(names, conditions, perceptions, group_decision_start)


def _read(text: str, declared: GroupDecisionStartNotice = DECLARED_START) -> object:
    return _reader(declared).read(YamlNode(read_yaml_document(text).value, AT))


class TestEffectNode:
    """EffectReader が、種類を鍵にした地図の節を効果の型に読むことを保証する。"""

    def test_sequence_of_direct_single_fields(self) -> None:
        """sequence の一覧に、欄が 1 つの raise_flag と、欄の無い no_effect を並べて書ける。"""
        assert _read("sequence: [{ raise_flag: bell_rang }, no_effect]") == SequenceEffect(
            steps=(RaiseFlagEffect(flag=BELL), NoEffect())
        )

    def test_kill_takes_whom_to_kill(self) -> None:
        """kill: { who: target } は、行為の相手をその場で死なせる KillEffect になる。"""
        assert _read("kill: { who: target }") == KillEffect(who=Target())

    def test_add_status_effect_takes_whom_what_and_how_long(self) -> None:
        """add_status_effect は、相手・宣言された状態・続く tick の数を持つ AddStatusEffectEffect になる。"""
        assert _read("add_status_effect: { who: target, status_effect: venom, ticks: 10 }") == AddStatusEffectEffect(
            who=Target(), status_effect=VENOM, ticks=Ticks(10)
        )

    def test_status_effect_for_a_single_tick_is_refused(self) -> None:
        """続く tick に 1 を書くと、1 回だけの痛手は damage で書くよう言って Unreadable になる。"""
        with pytest.raises(Unreadable, match="write damage for a single blow"):
            _read("add_status_effect: { who: target, status_effect: venom, ticks: 1 }")

    def test_unwritten_atmosphere_field_is_unchanged_and_null_is_absent(self) -> None:
        """change_atmosphere で書かなかった欄は変えず (Unchanged)、null を書いた匂いは無くす (NoSmell)。"""
        effect = _read("change_atmosphere: { spot: hall, lighting: pitch_dark, smell: null }")

        assert isinstance(effect, ChangeAtmosphereEffect)
        assert (effect.lighting, effect.temperature, effect.ambient_sound, effect.smell) == (
            Lighting.PITCH_DARK,
            Unchanged(),
            Unchanged(),
            NoSmell(),
        )

    def test_start_group_decision_takes_voters_and_choices_of_the_decision(self) -> None:
        """start_group_decision: exile は、集団の決定 exile に書いた投票する人と候補の選び方と、始まったときの知らせを持つ。"""
        assert _read("start_group_decision: exile") == StartGroupDecisionEffect(
            decision=EXILE, voters=EVERYONE_ALIVE, choices=EVERYONE_ALIVE, notice=DECLARED_START
        )

    def test_start_group_decision_can_write_its_own_start_notice(self) -> None:
        """start_group_decision に when_started を書くと、集団の決定に書いた知らせの代わりに、その文で始まりを知らせる。呼ばなかったときの文を書かなければ、無いものとして持つ。"""
        effect = _read(
            "start_group_decision: { decision: exile, when_started: { announcement: '{called_by}が亡骸を見つけた。' } }"
        )

        assert effect == StartGroupDecisionEffect(
            decision=EXILE,
            voters=EVERYONE_ALIVE,
            choices=EVERYONE_ALIVE,
            notice=GroupDecisionStartNotice(
                announcement=TextWithUnassignedPeople("{called_by}が亡骸を見つけた。"),
                announcement_without_caller=NoAnnouncementWithoutCaller(),
            ),
        )

    def test_start_group_decision_reads_the_text_for_starts_without_a_caller(self) -> None:
        """when_started に announcement_without_caller を書くと、始めた人がいないときの文として持つ。"""
        effect = _read(
            "start_group_decision: { decision: exile, when_started: "
            "{ announcement: '{called_by}が鐘を鳴らした。', announcement_without_caller: '鐘が鳴った。' } }"
        )

        assert effect == StartGroupDecisionEffect(
            decision=EXILE,
            voters=EVERYONE_ALIVE,
            choices=EVERYONE_ALIVE,
            notice=GroupDecisionStartNotice(
                announcement=TextWithUnassignedPeople("{called_by}が鐘を鳴らした。"),
                announcement_without_caller=TextWithUnassignedPeople("鐘が鳴った。"),
            ),
        )

    def test_own_start_notice_keeps_the_gathering_of_the_decision(self) -> None:
        """集団の決定の知らせに gathering があれば、start_group_decision に書いた when_started も同じ gathering で集まった人を言う (#2569)。"""
        gathering = Gathering(
            missing=EVERYONE_ALIVE,
            some_missing=TextWithUnassignedPeople("{missing}の姿は無かった。"),
            none_missing=TextWithUnassignedPeople("全員が集まった。"),
            only_listener_missing=TextWithUnassignedPeople("人が集まった。"),
        )
        declared = GroupDecisionStartNotice(
            announcement=TextWithUnassignedPeople("{called_by}が皆を呼んだ。{gathering}"),
            announcement_without_caller=NoAnnouncementWithoutCaller(),
            gathering=gathering,
        )

        effect = _read(
            "start_group_decision: { decision: exile, when_started: { announcement: '{called_by}が亡骸を見つけた。{gathering}' } }",
            declared,
        )

        assert isinstance(effect, StartGroupDecisionEffect)
        assert effect.notice == GroupDecisionStartNotice(
            announcement=TextWithUnassignedPeople("{called_by}が亡骸を見つけた。{gathering}"),
            announcement_without_caller=NoAnnouncementWithoutCaller(),
            gathering=gathering,
        )

    def test_own_start_notice_cannot_declare_its_own_gathering(self) -> None:
        """start_group_decision の when_started に gathering を書くと、知らない欄として Unreadable になる。集まった人の選び方は集団の決定に 1 つだけ書く。"""
        with pytest.raises(Unreadable):
            _read(
                "start_group_decision: { decision: exile, when_started: "
                "{ announcement: '{called_by}が呼んだ。', gathering: { missing: { where: always }, some_missing: '{missing}', none_missing: '' } } }"
            )

    def test_failure_text_is_not_a_field_of_effects(self) -> None:
        """効果の節に failure_text を書くと、種類の鍵が 2 つとして Unreadable になる。"""
        with pytest.raises(Unreadable) as raised:
            _read("raise_flag: bell_rang\nfailure_text: 鳴らない。\n")

        assert raised.value.flaw.location == DesignLocation("happening", "dusk", "effect")


class TestEffectsOnStateKeysOfAnotherKind:
    """物の状態の鍵を数・在庫・書いた文として扱う効果が、種類に合わない鍵を指すと、その効果の場所で Unreadable になることを保証する。"""

    @pytest.mark.parametrize(
        ("text", "kind"),
        [
            ("add_to_object_count: { key: bell_tower.cracked, amount: 1 }", "add_to_object_count"),
            ("subtract_from_object_count: { key: bell_tower.cracked, amount: 1 }", "subtract_from_object_count"),
            ("take_from_object_stock: { key: bell_tower.cracked, amount: 1 }", "take_from_object_stock"),
            ("write_text: { key: bell_tower.cracked, body_argument: message }", "write_text"),
            (
                "deposit_item_to_object: { who: actor, item_spec: coin, key: bell_tower.cracked }",
                "deposit_item_to_object",
            ),
            ("deposit_gold_to_object: { who: actor, amount: 1, key: bell_tower.cracked }", "deposit_gold_to_object"),
        ],
    )
    def test_flag_key_used_as_count_stock_or_text_is_unreadable_at_the_effect(self, text: str, kind: str) -> None:
        """旗の鍵 (鐘楼のひび) に数を足す・在庫を取る・文を書く効果は、素のドメイン例外ではなく、その効果の場所を付けた Unreadable になる。"""
        with pytest.raises(Unreadable) as raised:
            _read(text)

        assert raised.value.flaw.location == DesignLocation("happening", "dusk", f"effect.{kind}")


class TestTeleportSeenArriving:
    """teleport の効果が、任意で書ける着いたところの見え方 (seen_arriving) を、ふつうの知覚の宣言として読むことを保証する。"""

    def test_unwritten_seen_arriving_is_not_seen(self) -> None:
        """seen_arriving を書かない teleport は、着いた先で何も見えない (NotSeenArriving) 効果になる。"""
        effect = _read("teleport: { who: actor, to: hall }")

        assert isinstance(effect, TeleportEffect) and effect.seen_arriving == NotSeenArriving()

    def test_null_seen_arriving_is_not_seen(self) -> None:
        """seen_arriving に null を書くと、書かないときと同じく着いた先で何も見えない。"""
        effect = _read("teleport: { who: actor, to: hall, seen_arriving: null }")

        assert isinstance(effect, TeleportEffect) and effect.seen_arriving == NotSeenArriving()

    def test_written_seen_arriving_is_read_as_a_perception(self) -> None:
        """目撃の文と音を書くと、明るいとき・暗いときの文と、ささやき声の大きさの音を持つ見え方になる。"""
        effect = _read(
            "teleport:\n"
            "  who: actor\n"
            "  to: hall\n"
            "  seen_arriving:\n"
            "    witness: { clear: '{actor}が通気口から這い出してきた。', dim: 通気口のあたりで、何かが這い出してきた。 }\n"
            "    sound: { loudness: whisper, clear: 金属の擦れる音がした。, muffled: どこかで金属が擦れた。 }\n"
        )

        assert isinstance(effect, TeleportEffect) and isinstance(effect.seen_arriving, SeenArriving)
        perception = effect.seen_arriving.perception
        assert perception.witness.clear == TextWithUnassignedPeople("{actor}が通気口から這い出してきた。")
        assert perception.witness.dim == TextWithUnassignedPeople("通気口のあたりで、何かが這い出してきた。")
        assert isinstance(perception.sound, SoundDeclaration) and perception.sound.loudness is Loudness.WHISPER

    def test_unwritten_sound_takes_the_default_sound(self) -> None:
        """音を書かなければ、perceived_as と同じく perception_defaults の「物音がした。」が入る。"""
        effect = _read("teleport: { who: actor, to: hall, seen_arriving: { witness: { clear: '{actor}が現れた。' } } }")

        assert isinstance(effect, TeleportEffect) and isinstance(effect.seen_arriving, SeenArriving)
        sound = effect.seen_arriving.perception.sound
        assert isinstance(sound, SoundDeclaration) and sound.clear == TextWithUnassignedPeople("物音がした。")

    def test_null_sound_is_silent(self) -> None:
        """音に null を書くと、着いた先では見えるだけで音はしない。"""
        effect = _read(
            "teleport: { who: actor, to: hall, seen_arriving: { witness: { clear: '{actor}が現れた。' }, sound: null } }"
        )

        assert isinstance(effect, TeleportEffect) and isinstance(effect.seen_arriving, SeenArriving)
        assert effect.seen_arriving.perception.sound == Silent()

    @pytest.mark.parametrize(
        ("part", "at", "reason"),
        [
            (
                "announcement: { audience: { where: { all_of: [] } }, text: 誰かが来た。, salience: notable }",
                "effect.teleport.seen_arriving.announcement",
                "notice of a happening or reaction",
            ),
            ("on_failure: { clear: 何も起きなかった。 }", "effect.teleport.seen_arriving", "does not fail"),
            ("target: { clear: '{actor}が出てきた。' }", "effect.teleport.seen_arriving.target", "no target"),
        ],
    )
    def test_part_not_fitting_a_teleport_is_unreadable(self, part: str, at: str, reason: str) -> None:
        """知らせ・失敗の文・相手の文を書くと、瞬間移動には合わないので、seen_arriving (知らせはその announcement の欄) の場所を付けた Unreadable になる。"""
        with pytest.raises(Unreadable, match=reason) as raised:
            _read(
                f"teleport: {{ who: actor, to: hall, seen_arriving: {{ witness: {{ clear: '{{actor}}が現れた。' }}, {part} }} }}"
            )

        assert raised.value.flaw.location == DesignLocation("happening", "dusk", at)

    def test_unseen_witness_is_unreadable_at_seen_arriving(self) -> None:
        """seen_arriving の witness に unseen と書くと、着いたところは見せるために書くものなので、unseen にできないと言う Unreadable が seen_arriving の場所に付く。"""
        with pytest.raises(Unreadable, match="cannot be unseen") as raised:
            _read(
                "teleport: { who: actor, to: hall, seen_arriving:"
                " { witness: unseen, sound: { loudness: whisper, clear: 擦れた。, muffled: 擦れた。 } } }"
            )

        assert raised.value.flaw.location == DesignLocation("happening", "dusk", "effect.teleport.seen_arriving")

    def test_naming_the_origin_is_unreadable_at_seen_arriving(self) -> None:
        """目撃の文に {origin} を書くと、瞬間移動には来た道が無いので、seen_arriving の場所を付けた Unreadable になる。"""
        with pytest.raises(Unreadable) as raised:
            _read(
                "teleport: { who: actor, to: hall, seen_arriving: { witness: { clear: '{actor}が{origin}から来た。' } } }"
            )

        assert raised.value.flaw.location == DesignLocation("happening", "dusk", "effect.teleport.seen_arriving")
