from __future__ import annotations

from ai_rpg_world.game_world.domain.declaration.verb import (
    AnnouncementTo,
    HappeningNotice,
    NoFailureWitness,
    NoNotice,
    NoticedOnWaking,
    PerceptionDeclaration,
    SeenByNoOne,
    SightAt,
    Silent,
    SoundFrom,
)
from ai_rpg_world.game_world.domain.declaration.verb.monster_perceptions import (
    MonsterPerceptions,
    MonsterPerceptionsDeclaration,
)
from ai_rpg_world.game_world.domain.declaration.verb.person_perceptions import PersonPerceptions
from ai_rpg_world.game_world.domain.declaration.verb.sight_texts_declaration import SightTextsDeclaration
from ai_rpg_world.game_world.domain.declaration.verb.sound_declaration import SoundDeclaration
from ai_rpg_world.game_world.domain.design_flaw import DesignWarning
from ai_rpg_world.game_world.domain.perception import NoTarget, NotNoticedLater, NotSeenInDim, NotSeenWithoutActor
from ai_rpg_world.game_world.domain.sound.loudness import Loudness
from ai_rpg_world.game_world.domain.value_object import MonsterSpecId
from ai_rpg_world.game_world.infrastructure.scenario.condition_reader import ConditionReader
from ai_rpg_world.game_world.infrastructure.scenario.declared_names import DeclaredNames
from ai_rpg_world.game_world.infrastructure.scenario.kinded_node import split_kind
from ai_rpg_world.game_world.infrastructure.scenario.scenario_defaults import ScenarioDefaults
from ai_rpg_world.game_world.infrastructure.scenario.scenario_origins import ScenarioOrigins
from ai_rpg_world.game_world.infrastructure.scenario.value_readers import people_text, salience
from ai_rpg_world.game_world.infrastructure.scenario.yaml_node import YamlFields, YamlNode

_WITNESS = "witness"
_TARGET = "target"
_SOUND = "sound"
_SEEN_BY_NO_ONE = "unseen"
_ANNOUNCEMENT = "announcement"
_PERCEPTION_FIELDS = (_WITNESS, _TARGET, _SOUND, "seen_in_dark", "on_failure", "salience")
_MONSTER_PERCEPTION_ROWS = ("appeared", "left", "attacked", "fled", "died", "emerged", "vanished")
_PERSON_PERCEPTION_ROWS = ("fell", "died", "died_on_the_spot", "fell_on_the_way", "died_on_the_way")
_OWN_DEATH_ROWS = ("own_death_after_falling", "own_death_on_the_spot")
_NOTICE_KINDS = ("sight_at", "sound_from", "announcement_to")


class PerceptionReader:
    def __init__(
        self,
        defaults: ScenarioDefaults,
        perception_defaults: YamlNode,
        names: DeclaredNames,
        conditions: ConditionReader,
        warnings: list[DesignWarning],
        origins: ScenarioOrigins,
    ) -> None:
        self._origins = origins
        self._defaults = defaults
        self._perception_defaults = perception_defaults
        self._names = names
        self._conditions = conditions
        self._warnings = warnings

    def perception(self, node: YamlNode, has_target: bool, target_is_down: bool = False) -> PerceptionDeclaration:
        filled = self._defaults.fill("perception", node)
        _refuse_announcement(self._perception_defaults)
        _refuse_announcement(filled)
        fields = filled.fields(*_PERCEPTION_FIELDS)
        written_here = isinstance(node.value, dict) and _WITNESS in node.value
        return node.build(
            lambda: PerceptionDeclaration(
                witness=self._witness(self._written_or_default(fields, _WITNESS), written_here),
                target=self._noticed_on_waking(fields) if target_is_down else self._target(fields, has_target),
                sound=self._sound_or_silent(self._written_or_default(fields, _SOUND)),
                seen_in_dark=fields.required("seen_in_dark").boolean(),
                on_failure=self._on_failure(fields.required("on_failure")),
                salience=salience(fields.required("salience")),
            )
        )

    def monster_perceptions(self, node: YamlNode) -> MonsterPerceptions:
        fields = node.fields(*_MONSTER_PERCEPTION_ROWS)
        rows = {
            row: self.perception(fields.required(row), has_target=row == "attacked") for row in _MONSTER_PERCEPTION_ROWS
        }
        return node.build(lambda: MonsterPerceptions(**rows))

    def person_perceptions(self, node: YamlNode) -> PersonPerceptions:
        fields = node.fields(*_PERSON_PERCEPTION_ROWS, *_OWN_DEATH_ROWS)
        seen = {row: self.perception(fields.required(row), has_target=False) for row in _PERSON_PERCEPTION_ROWS}
        after_falling, on_the_spot = (people_text(fields.required(row)) for row in _OWN_DEATH_ROWS)
        return node.build(
            lambda: PersonPerceptions(**seen, own_death_after_falling=after_falling, own_death_on_the_spot=on_the_spot)
        )

    def monster_perceptions_of_kind(self, spec: MonsterSpecId, node: YamlNode) -> MonsterPerceptionsDeclaration:
        fields = node.fields(*_MONSTER_PERCEPTION_ROWS)
        written = {
            row: self.perception(perception, has_target=row == "attacked")
            for row in _MONSTER_PERCEPTION_ROWS
            if (perception := fields.optional(row)) is not None
        }
        return node.build(lambda: MonsterPerceptionsDeclaration(spec=spec, **written))

    def sight_texts(self, node: YamlNode) -> SightTextsDeclaration:
        fields = self._defaults.fill("sight_texts", node).fields("clear", "dim", "unseen_actor", "noticed_later")
        dim = fields.required("dim")
        unseen_actor = fields.required("unseen_actor")
        noticed_later = fields.required("noticed_later")
        return SightTextsDeclaration(
            clear=people_text(fields.required("clear")),
            dim=NotSeenInDim() if dim.is_null() else people_text(dim),
            unseen_actor=NotSeenWithoutActor() if unseen_actor.is_null() else people_text(unseen_actor),
            noticed_later=NotNoticedLater() if noticed_later.is_null() else people_text(noticed_later),
        )

    def sound(self, node: YamlNode) -> SoundDeclaration:
        fields = self._defaults.fill("sound", node).fields("loudness", "clear", "muffled")
        return SoundDeclaration(
            loudness=fields.required("loudness").enum(Loudness),
            clear=people_text(fields.required("clear")),
            muffled=people_text(fields.required("muffled")),
        )

    def notice(self, node: YamlNode) -> HappeningNotice | NoNotice:
        if node.is_null():
            return NoNotice()
        kinded = split_kind(node, _NOTICE_KINDS, explains_failure=False)
        if kinded.kind == "sight_at":
            fields = self._defaults.fill("sight_at", kinded.body).fields("spot", "texts", "salience")
            return node.build(
                lambda: SightAt(
                    spot=self._names.spot(fields.required("spot")),
                    texts=self.sight_texts(fields.required("texts")),
                    salience=salience(fields.required("salience")),
                )
            )
        if kinded.kind == "sound_from":
            fields = self._defaults.fill("sound_from", kinded.body).fields("spot", "sound", "salience")
            return node.build(
                lambda: SoundFrom(
                    spot=self._names.spot(fields.required("spot")),
                    sound=self.sound(fields.required("sound")),
                    salience=salience(fields.required("salience")),
                )
            )
        return self.announcement_to(kinded.body)

    def announcement_to(self, node: YamlNode) -> AnnouncementTo:
        fields = self._defaults.fill("announcement_to", node).fields("audience", "text", "salience")
        return node.build(
            lambda: AnnouncementTo(
                audience=self._conditions.people(fields.required("audience")),
                text=people_text(fields.required("text")),
                salience=salience(fields.required("salience")),
            )
        )

    def _written_or_default(self, fields: YamlFields, field: str) -> YamlNode:
        written = fields.optional(field)
        if written is not None:
            return written
        default = self._perception_defaults.fields(_WITNESS, _TARGET, _SOUND).optional(field)
        if default is None:
            return fields.required(field)
        self._warnings.append(
            DesignWarning(
                self._origins.locate(fields.node.child(field, None).written_at()),
                f"{field} is not written; the default text is used",
            )
        )
        return default

    def _witness(self, node: YamlNode, written_here: bool) -> SightTextsDeclaration | SeenByNoOne:
        if node.value != _SEEN_BY_NO_ONE:
            return self.sight_texts(node)
        # 既定から埋まると、書き忘れた操作が黙って誰にも見えなくなる
        if not written_here:
            raise node.unreadable("witness: unseen must be written in the declaration itself, not in defaults")
        return SeenByNoOne()

    def _target(self, fields: YamlFields, has_target: bool) -> SightTextsDeclaration | NoTarget:
        if not has_target:
            if fields.has(_TARGET):
                raise fields.required(_TARGET).unreadable("this action has no target to tell")
            return NoTarget()
        target = self._written_or_default(fields, _TARGET)
        return NoTarget() if target.is_null() else self.sight_texts(target)

    def _noticed_on_waking(self, fields: YamlFields) -> NoticedOnWaking | NoTarget:
        written = fields.optional(_TARGET)
        if written is None or written.is_null():
            return NoTarget()
        return NoticedOnWaking(people_text(written.fields("noticed_later").required("noticed_later")))

    def _sound_or_silent(self, node: YamlNode) -> SoundDeclaration | Silent:
        return Silent() if node.is_null() else self.sound(node)

    def _on_failure(self, node: YamlNode) -> SightTextsDeclaration | NoFailureWitness:
        return NoFailureWitness() if node.is_null() else self.sight_texts(node)


def _refuse_announcement(perception: YamlNode) -> None:
    # 知らせの相手は行為の前の世界で選ぶもので、知覚には選ぶ人がいない。null も断るのは、書けば届くと読めるから
    written = perception.value
    if isinstance(written, dict) and _ANNOUNCEMENT in written:
        raise perception.child(_ANNOUNCEMENT, written[_ANNOUNCEMENT]).unreadable(
            "a perception cannot announce; write the announcement as announcement_to"
            " in the notice of a happening or reaction instead"
        )
