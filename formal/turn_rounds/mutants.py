import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

MUTANTS = [
    (
        "TurnRounds.finish_turn が、預かった呼びかけを渡してから本人を呼ばれた人から外す",
        "              /\\ addressed' = IF mineCalls THEN (addressed1 \\ {p}) \\cup {p} ELSE addressed1 \\ {p}\n",
        "              /\\ addressed' = (IF mineCalls THEN addressed1 \\cup {p} ELSE addressed1) \\ {p}\n",
        "at_once.cfg",
        "CallGivesTheNextTurn",
    ),
    (
        "TurnRounds.open_round が、待っている人を起こさない (WaitingPeople.woken_after を呼ばない)",
        "        LET woken == [p \\in People |-> IF waiting[p] # NotWaiting /\\ Current - waiting[p] > WakeAfter\n"
        "                                       THEN NotWaiting ELSE waiting[p]]\n",
        "        LET woken == waiting\n",
        "one_by_one.cfg",
        "WaitingIsBounded",
    ),
    (
        "TurnRounds.finish_turn が、預かった観測を 2 回渡す",
        "IF x \\in mine THEN passed1[x] + 1 ELSE passed1[x]]\n",
        "IF x \\in mine THEN passed1[x] + 2 ELSE passed1[x]]\n",
        "at_once.cfg",
        "NoObservationPassedTwice",
    ),
    (
        "TurnRounds.finish_turn が、預かった観測を渡さずに残す",
        "              /\\ held' = [held1 EXCEPT ![p] = {}]\n",
        "              /\\ held' = held1\n",
        "at_once.cfg",
        "NothingHeldBetweenRounds",
    ),
    (
        "TurnRounds._skip_reason が、行為の途中の人に、呼ばれていても手番を回さない",
        '\\/ (r[p] = "middle" /\\ p \\in addressed)}\n',
        "\\/ FALSE}\n",
        "one_by_one.cfg",
        "CallGivesTheNextTurn",
    ),
    (
        "BeingTurnSteps.begin_choosing が、巡りの頭で誰にも考えさせない (TurnRounds.begin_choosing を呼ばない)",
        "           /\\ choosing' = d\n",
        "           /\\ choosing' = {}\n",
        "at_once.cfg",
        "Deadlock",
    ),
    (
        "TurnRounds.open_round が、手番の無かった人への呼びかけを次の巡りに持ち越す (AddressedPeople.only を呼ばない)",
        "           /\\ addressed' = addressed \\cap d\n",
        "           /\\ addressed' = addressed\n",
        "one_by_one.cfg",
        "MiddleTurnOnlyWhenCalled",
    ),
    (
        "TurnRounds.finish_turn が、自分の行為で自分に届いた呼びかけを消さずに残す",
        "              /\\ addressed' = IF mineCalls THEN (addressed1 \\ {p}) \\cup {p} ELSE addressed1 \\ {p}\n",
        "              /\\ addressed' = IF mineCalls \\/ (passedNow /\\ cl /\\ q = p)\n"
        "                             THEN addressed1 \\cup {p} ELSE addressed1 \\ {p}\n",
        "one_by_one.cfg",
        "MiddleTurnOnlyWhenCalled",
    ),
    (
        "ChoiceFailureStreak.broken が、選べた手番のあとも、失敗がまたがった巡りを覚えている",
        '               rounds1 == IF outcome = "failed" THEN streakRounds \\cup {Current} ELSE {}\n',
        '               rounds1 == IF outcome = "failed" THEN streakRounds \\cup {Current} ELSE streakRounds\n',
        "resuming_at_once.cfg",
        "NobodyGivesUpWithinOneRound",
    ),
    (
        "TurnRounds.finish_turn が、預かった観測を渡さずに捨てる",
        "              /\\ passedOn' = [x \\in Observations |-> IF x \\in mine THEN passed1[x] + 1 ELSE passed1[x]]\n",
        "              /\\ passedOn' = passed1\n",
        "at_once.cfg",
        "EveryObservationIsPassedOrHeld",
    ),
    (
        "ObservationsHeldWhileChoosing.hold が、観測を預からずに捨てる",
        "               held1 == IF isHeld THEN [held EXCEPT ![q] = @ \\cup {o}] ELSE held\n",
        "               held1 == held\n",
        "at_once.cfg",
        "EveryObservationIsPassedOrHeld",
    ),
    (
        "TurnRounds.finish_turn が、預かった目立つ出来事を渡したあとで、待つのを始める",
        "              /\\ waiting' = IF mineWakes THEN [waiting2 EXCEPT ![p] = NotWaiting] ELSE waiting2\n",
        "              /\\ waiting' = waiting2\n",
        "at_once.cfg",
        "WakingGivesTheNextTurn",
    ),
    (
        "TurnRounds._pass_on が、すぐ渡した目立つ出来事で待つ人を起こさない",
        "               waiting1 == IF passedNow /\\ wk THEN [waiting EXCEPT ![q] = NotWaiting] ELSE waiting\n",
        "               waiting1 == waiting\n",
        "one_by_one.cfg",
        "WakingGivesTheNextTurn",
    ),
    (
        "TurnRounds._pass_on が、時間を進めたときの目立つ出来事で待つ人を起こさない",
        "              /\\ waiting' = IF emit /\\ wk THEN [waiting EXCEPT ![q] = NotWaiting] ELSE waiting\n",
        "              /\\ waiting' = waiting\n",
        "one_by_one.cfg",
        "WakingGivesTheNextTurn",
    ),
    (
        "TurnRounds.finish_turn が、待つと決めた人を待たせない",
        '               waiting2 == IF outcome = "waited" \\/ waitsAfterFailing THEN [waiting1 EXCEPT ![p] = Current]\n'
        "                           ELSE waiting1\n",
        "               waiting2 == waiting1\n",
        "one_by_one.cfg",
        "RestEndsOnlyForAReason",
    ),
    (
        "WaitingPeople.woken_after が、待つ人を 1 巡り早く起こす",
        "Current - waiting[p] > WakeAfter\n",
        "Current - waiting[p] >= WakeAfter\n",
        "one_by_one.cfg",
        "RestEndsOnlyForAReason",
    ),
    (
        "TurnRounds._skip_reason が、動けない人にも手番を回す",
        '\\/ (r[p] = "middle" /\\ p \\in addressed)}\n',
        '\\/ (r[p] = "middle" /\\ p \\in addressed) \\/ r[p] = "unable"}\n',
        "one_by_one.cfg",
        "UnablePeopleGetNoTurn",
    ),
    (
        "TurnRounds.finish_turn が、預かった観測が 2 つ以上あっても、1 つだけ渡して残りを捨てる",
        "IF x \\in mine THEN passed1[x] + 1 ELSE passed1[x]]\n",
        "IF x \\in mine /\\ (\\A y \\in mine : x <= y)\n"
        "                                                THEN passed1[x] + 1 ELSE passed1[x]]\n",
        "at_once_three_people.cfg",
        "EveryObservationIsPassedOrHeld",
    ),
    (
        "WaitingPeople.woken_after が、渡された巡り数を見ずに、いつも 1 巡りで起こす",
        "Current - waiting[p] > WakeAfter\n",
        "Current - waiting[p] > 1\n",
        "one_by_one_longer_rest.cfg",
        "RestEndsOnlyForAReason",
    ),
    (
        "TurnRounds.finish_turn が、手を打った人まで待たせる",
        'IF outcome = "waited" \\/ waitsAfterFailing THEN',
        'IF outcome \\in {"waited", "acted"} \\/ waitsAfterFailing THEN',
        "one_by_one.cfg",
        "FreePeopleAreSkippedOnlyForAReason",
    ),
    (
        "TurnRounds.notice_observation が、呼びかけと目立つ出来事だけを預け、ほかは選んでいる人にもすぐ渡す",
        "               isHeld == emit /\\ q \\in ch\n",
        "               isHeld == emit /\\ q \\in ch /\\ (wk \\/ cl)\n",
        "at_once.cfg",
        "NothingIsPassedWhileChoosing",
    ),
    (
        "PlayRounds が、世界が終わったかを問わずに、次の巡りを始める",
        "    /\\ ~worldEnded /\\ ~givenUp /\\ closed < roundLimit\n",
        "    /\\ ~givenUp /\\ closed < roundLimit\n",
        "one_by_one.cfg",
        "NoRoundAfterTheWorldEnds",
    ),
    (
        "EndPlaySession が、残りの人に考えるのをやめさせずに終える (let_everyone_stop_choosing を呼ばない)",
        'THEN "stopping" ELSE "open"\n',
        'THEN "stopped" ELSE "open"\n',
        "held_when_stopped.cfg",
        "NothingHeldWhenStopped",
    ),
    (
        "TurnRounds.let_everyone_stop_choosing が、預かった観測を渡さずに捨てる",
        "IF o \\in heldByAnyone THEN passedOn[o] + 1 ELSE passedOn[o]]\n",
        "passedOn[o]]\n",
        "at_once.cfg",
        "EveryObservationIsPassedOrHeld",
    ),
    (
        "TurnRounds.let_everyone_stop_choosing が、預かった観測を 2 回渡す",
        "IF o \\in heldByAnyone THEN passedOn[o] + 1 ELSE passedOn[o]]\n",
        "IF o \\in heldByAnyone THEN passedOn[o] + 2 ELSE passedOn[o]]\n",
        "at_once.cfg",
        "NoObservationPassedTwice",
    ),
    (
        "TurnRounds.let_everyone_stop_choosing が、考えるのをやめさせずに預かりを渡す",
        "    /\\ choosing' = {}\n    /\\ held' = [p \\in People |-> {}]\n    /\\ passedWhileChoosing'",
        "    /\\ choosing' = choosing\n    /\\ held' = [p \\in People |-> {}]\n    /\\ passedWhileChoosing'",
        "at_once.cfg",
        "NothingIsPassedWhileChoosing",
    ),
    (
        "PlayRounds が、失敗の連続で止めると決まったら、巡りを閉じずに止める",
        "phase' = IF worldEnded \\/ ended THEN",
        "phase' = IF givenUp1 \\/ worldEnded \\/ ended THEN",
        "resuming_at_once.cfg",
        "OnlyTheWorldEndingStopsMidRound",
    ),
    (
        "TurnRounds.resume が、諦めた印を消さない",
        "    /\\ givenUp' = FALSE\n",
        "    /\\ givenUp' = givenUp\n",
        "resuming_at_once.cfg",
        "ResumedPlayDoesNotStopAtOnce",
    ),
    (
        "TurnRounds.resume が、失敗の続きがまたがった巡りを消さない",
        "    /\\ streakRounds' = IF givenUp THEN {} ELSE streakRounds\n",
        "    /\\ streakRounds' = streakRounds\n",
        "resuming_at_once.cfg",
        "NobodyGivesUpWithinOneRound",
    ),
    (
        "TurnRounds.resume が、巡りの上限を延ばさない",
        "    /\\ roundLimit' = closed + MaxRounds\n",
        "    /\\ roundLimit' = roundLimit\n",
        "resuming_one_by_one.cfg",
        "ResumedPlayDoesNotStopAtOnce",
    ),
    (
        "TurnRounds.resume が、失敗で待ちに入った人を起こさない",
        "IF givenUp /\\ p \\in waitingAfterFailing THEN NotWaiting",
        "IF FALSE THEN NotWaiting",
        "resuming_at_once.cfg",
        "EveryoneWhoOnlyFailedActsAfterResuming",
    ),
    (
        "TurnRounds.resume が、自分で待つと決めた人まで起こす",
        "IF givenUp /\\ p \\in waitingAfterFailing THEN NotWaiting",
        "IF givenUp THEN NotWaiting",
        "resuming_at_once.cfg",
        "RestEndsOnlyForAReason",
    ),
    (
        "GameWorldPlay._resumable_from が、世界が終わった run を断らない",
        '    /\\ phase = "stopped"\n    /\\ ~worldEnded\n',
        '    /\\ phase = "stopped"\n',
        "resuming_at_once.cfg",
        "EndedWorldIsNotResumed",
    ),
    (
        "TurnRounds.leave_turn_due が、断られた人に預かった観測を渡さずに残す",
        "              /\\ held' = [held EXCEPT ![p] = {}]\n              /\\ passedOn' = [x \\in Observations |-> IF x \\in mine",
        "              /\\ held' = held\n              /\\ passedOn' = [x \\in Observations |-> IF x \\in mine",
        "held_when_stopped.cfg",
        "NothingHeldWhenStopped",
    ),
    (
        "PlayRounds が、断られた人の手番を残さない (TurnRounds.leave_turn_due の代わりに何もしない)",
        "              /\\ refused' = refused \\cup {p}\n",
        "              /\\ refused' = refused\n",
        "resuming_at_once.cfg",
        "Deadlock",
    ),
    (
        "TurnRounds.take_up_round が、中断した巡りの残りの手番を誰にも考えさせない",
        "    /\\ choosing' = IF refused # {} THEN refused ELSE choosing\n",
        "    /\\ choosing' = choosing\n",
        "resuming_at_once.cfg",
        "Deadlock",
    ),
    (
        "TurnRounds.take_up_round が、中断した巡りで手を打った人にも、もう一度考えさせる",
        "    /\\ choosing' = IF refused # {} THEN refused ELSE choosing\n",
        "    /\\ choosing' = IF refused # {} THEN due ELSE choosing\n",
        "resuming_at_once.cfg",
        "TypeOK",
    ),
    (
        "PlayRounds が、断られた人の手番を残したまま巡りを閉じて時間を進める",
        "    /\\ finished = due\n",
        "    /\\ finished \\cup refused = due /\\ choosing = {}\n",
        "resuming_at_once.cfg",
        "NoTimePassesWithTurnsLeft",
    ),
    (
        "1 人ずつ考えるとき、断られた人を、まだ考えていない人として先頭に残す",
        "            Order[i] \\in choosing /\\ \\A k \\in 1..(i - 1) : Order[k] \\notin choosing]",
        "            Order[i] \\in due \\ finished /\\ \\A k \\in 1..(i - 1) : Order[k] \\notin due \\ finished]",
        "resuming_one_by_one.cfg",
        "Deadlock",
    ),
]


def run_tlc(directory: Path, config: str) -> str:
    return subprocess.run(
        ["tlc", "-workers", "8", "-metadir", str(directory / "meta"), "-config", config, "TurnRounds.tla"],
        cwd=directory,
        capture_output=True,
        text=True,
        timeout=600,
    ).stdout


def main() -> int:
    source = (HERE / "TurnRounds.tla").read_text(encoding="utf-8")
    failed = 0
    for name, old, new, config, expected in MUTANTS:
        if source.count(old) != 1:
            print(f"STALE  {name}: the model no longer has exactly one copy of the text this mutant changes")
            failed += 1
            continue
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "TurnRounds.tla").write_text(source.replace(old, new), encoding="utf-8")
            shutil.copy(HERE / config, directory / config)
            out = run_tlc(directory, config)
        if (expected == "Deadlock" and "Deadlock reached" in out) or f"Invariant {expected} is violated" in out:
            print(f"CAUGHT {name}: {expected} is violated ({config})")
        else:
            verdict = next(
                (line for line in out.splitlines() if "violated" in line or "No error" in line or "Error" in line),
                out[-300:],
            )
            print(f"MISSED {name}: expected {expected} to be violated ({config}), got: {verdict}")
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
