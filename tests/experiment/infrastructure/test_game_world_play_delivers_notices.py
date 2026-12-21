from __future__ import annotations

import hashlib
from pathlib import Path

from ai_rpg_world.being.application.being_store import BeingSession
from ai_rpg_world.being.contract import TextWithPeople
from ai_rpg_world.being.domain.short_term_memory import Perception
from ai_rpg_world.being.infrastructure.scripted_backstory_writer import ScriptedBackstoryWriter
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter
from ai_rpg_world.experiment.infrastructure.game_world_play import GameWorldPlay, GameWorldWriters
from ai_rpg_world.experiment.infrastructure.game_world_play_settings import GameWorldPlaySettings
from ai_rpg_world.experiment.infrastructure.murmuring_action_choosing import MurmuringActionChoosing
from ai_rpg_world.game_world.application.world_store import WorldSession
from ai_rpg_world.game_world.domain.declaration.declared_nouns import DeclaredNouns
from ai_rpg_world.game_world.domain.person import DeclaredOutcome, WorldHappening
from ai_rpg_world.game_world.domain.value_object import Damage, OutcomeId, PersonId, Rate, SpotId
from ai_rpg_world.game_world.domain.whereabouts import PersonBody
from ai_rpg_world.game_world.infrastructure.scenario.scenario_loader import load_scenario
from tests.game_world.support.unwatched_for_tests import UNWATCHED

_MINE_VILLAGE_V2 = Path(__file__).parents[3] / "data" / "scenarios" / "mine_village_v2.yaml"
HARU = PersonId("haru")


def _started_play() -> tuple[GameWorldPlay, DeclaredNouns]:
    loaded = load_scenario(_MINE_VILLAGE_V2)
    play = GameWorldPlay(
        scenario_path=_MINE_VILLAGE_V2,
        scenario=loaded,
        scenario_hash=hashlib.sha256(_MINE_VILLAGE_V2.read_bytes()).hexdigest(),
        settings=GameWorldPlaySettings(),
        writers=GameWorldWriters(
            action_choosing=MurmuringActionChoosing(),
            episode_writer=ScriptedEpisodeWriter(),
            backstory_writer=ScriptedBackstoryWriter(),
        ),
        round_limit=1,
    )
    play._start(play._start_command)
    return play, loaded.design.nouns


def _perceived_by_haru(play: GameWorldPlay) -> list[str]:
    haru = play._play_scope.run(lambda session: session.casts().get(play.world).being_of(HARU))

    def texts(session: BeingSession) -> list[str]:
        perceived = []
        for experience in session.short_term_memories().get(haru).experiences:
            if isinstance(experience, Perception):
                body = experience.observation.body
                perceived.append(body.template if isinstance(body, TextWithPeople) else body)
        return perceived

    return play._being_scope.run(texts)


def _haru_falls(session: WorldSession) -> None:
    session.aggregates().vitals(HARU).take_damage(
        Damage(10_000), session.facts().now(), WorldHappening(), happened=UNWATCHED
    )


class TestGameWorldPlayDeliversNotices:
    """GameWorldPlay の run の配線で、着いたとき・目が覚めたとき・気を失ったまま世界から外れたときに、本人を動かす Being の短期記憶に知らせが入ることを保証する。"""

    def test_person_who_arrives_perceives_who_is_there(self) -> None:
        """廃坑の山村 v2 で、北の竪坑の口にいたハルが南の横坑の口に着いて確定すると、ハルの短期記憶に、まだ名を知らないゲンとサヨを姿 (綿入れの若い娘、煤けた上着の初老の男) で書いた「ここには…がいる。」の場面が 1 つ入る。2 人の並びは決めない。"""
        play, nouns = _started_play()
        before = _perceived_by_haru(play)

        play._scope.run(
            lambda session: (
                session.aggregates()
                .whereabouts()
                .teleport(PersonBody(HARU), nouns.spot_of(SpotId("south_adit_mouth")), session.facts().now())
            )
        )

        (scene,) = _perceived_by_haru(play)[len(before) :]
        assert (
            scene.startswith("ここには"),
            "綿入れを着込んだ若い娘" in scene,
            "煤けた坑夫の上着を着た初老の男" in scene,
        ) == (
            True,
            True,
            True,
        )

    def test_person_who_wakes_perceives_waking_then_the_scene(self) -> None:
        """北の竪坑の口で倒れたハルが起き上がって確定すると、ハルの短期記憶に「目が覚めた。」、続いて同じ場所にいるミオの場面が入る。"""
        play, _ = _started_play()
        play._scope.run(_haru_falls)
        before = _perceived_by_haru(play)

        play._scope.run(lambda session: session.aggregates().vitals(HARU).revive(Rate(0.5), session.facts().now()))

        assert _perceived_by_haru(play)[len(before) :] == ["目が覚めた。", "ここにはミオがいる。"]

    def test_person_who_leaves_unconscious_perceives_the_outcome(self) -> None:
        """気を失ったハルが「取り残された」に決まって体ごと世界から外れて確定すると、ハルの短期記憶に「あなたは坑道に取り残された。」が入る。"""
        play, nouns = _started_play()
        play._scope.run(_haru_falls)
        before = _perceived_by_haru(play)

        def stranded(session: WorldSession) -> None:
            stranded = DeclaredOutcome(nouns.outcome_of(OutcomeId("stranded")))
            session.aggregates().outcomes().decide(HARU, stranded, session.facts().now())
            session.aggregates().whereabouts().remove(PersonBody(HARU))

        play._scope.run(stranded)

        assert _perceived_by_haru(play)[len(before) :] == ["あなたは坑道に取り残された。"]
