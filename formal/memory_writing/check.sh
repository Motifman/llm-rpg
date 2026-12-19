#!/usr/bin/env bash
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(git -C "$HERE" rev-parse --show-toplevel)"
OUT="$HERE/out"
TLC_VERSION="TLC2 Version 2.19 of 08 August 2024 (rev: 5a47802)"
SYNC_COMMIT="$(sed -n 's/^sync commit: *//p' "$ROOT/.claude/skills/memory-writing-model/SKILL.md")"
COVERED=(
  src/ai_rpg_world/being/domain/short_term_memory.py
  src/ai_rpg_world/being/domain/turns_written_in_episodes.py
  src/ai_rpg_world/being/domain/memory_turn.py
  src/ai_rpg_world/being/application/end_being_turn.py
  src/ai_rpg_world/being/application/choose_action.py
  src/ai_rpg_world/being/application/add_backstory_to_short_term_memory.py
  src/ai_rpg_world/being/application/episode_writing.py
  src/ai_rpg_world/being/application/leave_environment.py
  src/ai_rpg_world/being/application/write_episodes_on_leaving.py
  src/ai_rpg_world/being/application/handlers/write_episodes_handler.py
  src/ai_rpg_world/being/application/handlers/write_backstory_handler.py
  src/ai_rpg_world/being/infrastructure/memory_writing_on_threads.py
  src/ai_rpg_world/eventing/async_delivery.py
  src/ai_rpg_world/eventing/dispatcher.py
  src/ai_rpg_world/play_session/application/end_play_session.py
  src/ai_rpg_world/play_session/application/resume_play_session.py
  src/ai_rpg_world/experiment/infrastructure/game_world_play.py
)

command -v tlc >/dev/null || { echo "tlc not found; see .claude/skills/memory-writing-model/SKILL.md (Setup)"; exit 2; }
version="$(tlc 2>&1 | grep -m1 '^TLC2 Version')"
[ "$version" = "$TLC_VERSION" ] || echo "warning: expected '$TLC_VERSION', got '$version'"

if [ -n "$SYNC_COMMIT" ] && git -C "$ROOT" cat-file -e "$SYNC_COMMIT^{commit}" 2>/dev/null; then
  changed="$(git -C "$ROOT" diff --name-only "$SYNC_COMMIT" -- "${COVERED[@]}")"
  if [ -n "$changed" ]; then
    echo "covered code changed since sync commit $SYNC_COMMIT; check the model still describes it:"
    echo "$changed" | sed 's/^/  /'
  fi
else
  echo "warning: sync commit '$SYNC_COMMIT' is not in this checkout"
fi

mkdir -p "$OUT"
status=0
check() {
  local config="$1" expect="$2" invariant="$3"
  local log="$OUT/${config%.cfg}.log"
  (cd "$HERE" && tlc -workers 8 -metadir "$OUT/meta-${config%.cfg}" -config "$config" MemoryWriting.tla >"$log" 2>&1)
  local got
  if grep -q "Invariant $invariant is violated" "$log"; then got=violated
  elif grep -q "No error has been found" "$log"; then got=holds
  else got=error; fi
  local states; states="$(grep 'distinct states found' "$log" | tail -1 | sed 's/.* \([0-9,]*\) distinct.*/\1/')"
  if [ "$got" = "$expect" ]; then
    printf 'OK    %-34s %-22s %s (%s distinct states)\n' "$config" "$invariant" "$got" "$states"
  else
    printf 'FAIL  %-34s %-22s expected %s, got %s; read %s\n' "$config" "$invariant" "$expect" "$got" "$log"
    status=1
  fi
}

check no_duplicates.cfg                 holds    NoEpisodeWrittenTwice
check no_duplicates_long.cfg            holds    NoEpisodeWrittenTwice
check no_loss_when_leave_waits.cfg      holds    NoSilentLoss
check no_loss_when_leave_waits_long.cfg holds    NoSilentLoss
check no_loss.cfg                       holds    NoSilentLoss
check stops_on_defect.cfg               holds    DefectStopsTheRun

if [ "${1:-}" = "--mutants" ]; then
  python3 "$HERE/mutants.py" || status=1
fi
exit $status
