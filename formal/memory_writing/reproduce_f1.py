import re
import sys

from tests.event_handoff_helpers import discard_events
from tests.support.being_scope import in_memory_being_scope

from ai_rpg_world.being.application.episode_writing import AddEpisodesToMemory, AddEpisodesToMemoryCommand
from ai_rpg_world.being.application.leave_environment import LeaveEnvironment, LeaveEnvironmentCommand
from ai_rpg_world.being.application.memory_writing_in_background import MemoryWritingInBackground
from ai_rpg_world.being.application.write_episodes_on_leaving import WriteEpisodesOnLeaving
from ai_rpg_world.being.contract import UNKNOWN, Observation, ObservedTime, SeenOrHeard
from ai_rpg_world.being.domain.being import Being
from ai_rpg_world.being.domain.being_attachment import BeingAttachment
from ai_rpg_world.being.domain.being_id import BeingId
from ai_rpg_world.being.domain.episode_writer import EpisodeContent, EpisodeContents
from ai_rpg_world.being.domain.persona import Persona
from ai_rpg_world.being.domain.short_term_memory import Backstory, ShortTermMemory, ShortTermMemoryRangeFilledEvent
from ai_rpg_world.being.infrastructure.in_memory_being_repository import InMemoryBeingRepository
from ai_rpg_world.being.infrastructure.in_memory_episode_repository import InMemoryEpisodeRepository
from ai_rpg_world.being.infrastructure.in_memory_memory_turn_clock import InMemoryMemoryTurnClock
from ai_rpg_world.being.infrastructure.in_memory_short_term_memory_repository import InMemoryShortTermMemoryRepository
from ai_rpg_world.being.infrastructure.scripted_episode_writer import ScriptedEpisodeWriter

GEN = BeingId("gen")
LAST_TURN = 20


def seen(body: str) -> Observation:
    return Observation(
        body=body,
        route=SeenOrHeard(),
        time=ObservedTime(display="1日目 朝"),
        subject_is_self=False,
        subject_name=UNKNOWN,
        source=UNKNOWN,
        place=UNKNOWN,
        addressed_to_self=UNKNOWN,
    )


beings = InMemoryBeingRepository()
beings.add_if_absent(
    Being(
        being_id=GEN,
        persona=Persona(name="ゲン"),
        attachment=BeingAttachment(environment_id="mine#1", environment_name="廃坑の山村"),
    )
)
memories = InMemoryShortTermMemoryRepository(handoff=discard_events)
episodes = InMemoryEpisodeRepository(handoff=discard_events)
clock = InMemoryMemoryTurnClock()
clock.replace_all_by_being(GEN, turn=LAST_TURN)


def scope():
    return in_memory_being_scope(beings=beings, short_term_memories=memories, episodes=episodes, memory_turns=clock)


memory = ShortTermMemory.empty(GEN)
for turn in range(1, LAST_TURN + 1):
    memory.perceive(seen(f"出来事{turn}"), current_turn=turn)
    memory.end_turn(turn=turn)
[filled] = [e for e in memory.get_events() if isinstance(e, ShortTermMemoryRangeFilledEvent)]
memory.clear_events()
memories.save(memory)
in_background = {f"出来事{n}" for n in range(1, LAST_TURN + 1)} & {
    m for e in filled.experiences_to_write_in_episodes for m in re.findall(r"出来事\d+", repr(e))
}


class BackstoryFinishedEpisodesStillWriting(MemoryWritingInBackground):
    def take_in_finished(self, being_id: BeingId) -> None:
        raise AssertionError("leaving waits through finish")

    def finish(self, being_id: BeingId) -> bool:
        waiting = memories.get(being_id)
        waiting.add_backstory(Backstory(flow="いきさつ", mood="", written_turn=LAST_TURN, until_turn=filled.until_turn))
        waiting.clear_events()
        memories.save(waiting)
        return False


writer = ScriptedEpisodeWriter()
LeaveEnvironment(
    scope=scope(),
    writing_in_background=BackstoryFinishedEpisodesStillWriting(),
    write_episodes=WriteEpisodesOnLeaving(scope(), writer),
).execute(LeaveEnvironmentCommand(GEN))
on_leaving = set(re.findall(r"出来事\d+", writer.written[0][1]))

late = AddEpisodesToMemoryCommand(
    being_id=GEN,
    contents=EpisodeContents(contents=(EpisodeContent(index="遅れた範囲", body="遅れた範囲"),)),
    environment_name="廃坑の山村",
    written_turn=LAST_TURN,
    written_until=filled.until_turn,
)
result = scope().run(lambda s: AddEpisodesToMemory(s.episodes(), s.short_term_memories()).add(late))
lost = sorted(in_background - on_leaving, key=lambda m: int(m[3:]))

print(
    f"background episodes job (until turn {filled.until_turn}) holds: {sorted(in_background, key=lambda m: int(m[3:]))}"
)
print(f"written on leaving: {sorted(on_leaving, key=lambda m: int(m[3:]))}")
print(f"late background result: already_written={result.already_written}, written={len(result.written)}")
print(f"lost: {lost}")
sys.exit(1 if lost and result.already_written else 0)
