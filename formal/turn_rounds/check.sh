#!/usr/bin/env bash
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(git -C "$HERE" rev-parse --show-toplevel)"
OUT="$HERE/out"
TLC_VERSION="TLC2 Version 2.19 of 08 August 2024 (rev: 5a47802)"
SYNC_COMMIT="$(sed -n 's/^sync commit: *//p' "$ROOT/.claude/skills/turn-rounds-model/SKILL.md")"
COVERED=(
  src/ai_rpg_world/play_session/domain/turn_rounds.py
  src/ai_rpg_world/play_session/domain/waiting_people.py
  src/ai_rpg_world/play_session/domain/observations_held_while_choosing.py
  src/ai_rpg_world/play_session/domain/choice_failure_streak.py
  src/ai_rpg_world/play_session/domain/failures_by_person.py
  src/ai_rpg_world/play_session/domain/open_round.py
  src/ai_rpg_world/play_session/domain/addressed_people.py
  src/ai_rpg_world/play_session/application/beings_taking_turns.py
  src/ai_rpg_world/play_session/application/play_rounds.py
  src/ai_rpg_world/play_session/application/hand_observation_to_being.py
  src/ai_rpg_world/play_session/application/end_play_session.py
  src/ai_rpg_world/play_session/application/resume_play_session.py
  src/ai_rpg_world/play_session/infrastructure/persistence/turn_rounds_codec.py
  src/ai_rpg_world/game_world/application/accept_world_time_passage.py
  src/ai_rpg_world/experiment/infrastructure/game_world_play.py
)

command -v tlc >/dev/null || { echo "tlc not found; see .claude/skills/turn-rounds-model/SKILL.md (Setup)"; exit 2; }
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
  (cd "$HERE" && tlc -workers 8 -metadir "$OUT/meta-${config%.cfg}" -config "$config" TurnRounds.tla >"$log" 2>&1)
  local got
  if grep -q "Invariant .* is violated" "$log" && { [ "$expect" = holds ] || grep -q "Invariant $invariant is violated" "$log"; }; then got=violated
  elif grep -q "Deadlock reached" "$log"; then got=deadlock
  elif grep -q "No error has been found" "$log"; then got=holds
  else got=error; fi
  local states; states="$(grep 'distinct states found' "$log" | tail -1 | sed 's/.* \([0-9,]*\) distinct.*/\1/')"
  if [ "$got" = "$expect" ]; then
    printf 'OK    %-36s %-24s %s (%s distinct states)\n' "$config" "$invariant" "$got" "$states"
  else
    printf 'FAIL  %-36s %-24s expected %s, got %s; read %s\n' "$config" "$invariant" "$expect" "$got" "$log"
    status=1
  fi
}

check at_once.cfg           holds    twelve-safety-properties
check at_once_three_people.cfg holds twelve-safety-properties
check one_by_one.cfg        holds    twelve-safety-properties
check one_by_one_longer_rest.cfg holds twelve-safety-properties
check held_when_stopped.cfg violated NothingHeldWhenStopped
check held_when_stopped_at_round_end.cfg holds NothingHeldWhenStopped
check held_when_giving_up.cfg holds OnlyTheWorldEndingLeavesObservationsHeld

if [ "${1:-}" = "--mutants" ]; then
  python3 "$HERE/mutants.py" || status=1
fi
exit $status
