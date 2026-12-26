---- MODULE TurnRounds ----
EXTENDS Naturals, FiniteSets

CONSTANTS People, MaxRounds, WakeAfter, MaxObservations, FailuresToGiveUp, RoundsToGiveUp,
          FailuresBeforeWaiting, AtOnce, MaxResumes, MayRefuse

Readiness == {"free", "middle", "unable"}
Outcomes == {"acted", "waited", "failed", "no_action"}
Observations == 1..MaxObservations
NotWaiting == 0

VARIABLES
    phase, closed, due, finished, choosing, held, waiting, failures, streak, streakRounds,
    givenUp, addressed, worldEnded, nextObservation, wakes, calls, passedOn,
    calledPending, callMissed, wokenPending, wakeMissed, skippedFree, uncalledTurn,
    restLeft, restCutShort, unableTurn, restReason, skippedWithoutReason, passedWhileChoosing,
    roundLimit, resumes, justResumed, waitingAfterFailing, everChoseToWait, someoneChose, gaveUpWithinOneRound,
    stillSkippedAfterResuming, refused, closedWithTurnLeft

refusal == <<refused, closedWithTurnLeft>>

resuming == <<roundLimit, resumes, justResumed, waitingAfterFailing, everChoseToWait, someoneChose, gaveUpWithinOneRound,
              stillSkippedAfterResuming>>

vars == <<phase, closed, due, finished, choosing, held, waiting, failures, streak, streakRounds,
          givenUp, addressed, worldEnded, nextObservation, wakes, calls, passedOn,
          calledPending, callMissed, wokenPending, wakeMissed, skippedFree, uncalledTurn,
          restLeft, restCutShort, unableTurn, restReason, skippedWithoutReason, passedWhileChoosing, resuming,
          refusal>>

Current == closed + 1
GivenUpBeforeResuming == {"after giving up", "into the open round after giving up"}
FirstRoundAfterGivingUp == {"first round after giving up", "into the open round after giving up"}
Order == CHOOSE f \in [1..Cardinality(People) -> People] : \A i, j \in DOMAIN f : i # j => f[i] # f[j]
FirstRemaining ==
    Order[CHOOSE i \in DOMAIN Order :
            Order[i] \in choosing /\ \A k \in 1..(i - 1) : Order[k] \notin choosing]

Init ==
    /\ phase = "between"
    /\ closed = 0
    /\ due = {}
    /\ finished = {}
    /\ choosing = {}
    /\ held = [p \in People |-> {}]
    /\ waiting = [p \in People |-> NotWaiting]
    /\ failures = [p \in People |-> 0]
    /\ streak = 0
    /\ streakRounds = {}
    /\ givenUp = FALSE
    /\ addressed = {}
    /\ worldEnded = FALSE
    /\ nextObservation = 1
    /\ wakes = [o \in Observations |-> FALSE]
    /\ calls = [o \in Observations |-> FALSE]
    /\ passedOn = [o \in Observations |-> 0]
    /\ calledPending = {}
    /\ callMissed = FALSE
    /\ wokenPending = {}
    /\ wakeMissed = FALSE
    /\ skippedFree = [p \in People |-> 0]
    /\ uncalledTurn = FALSE
    /\ restLeft = [p \in People |-> 0]
    /\ restCutShort = FALSE
    /\ unableTurn = FALSE
    /\ restReason = {}
    /\ skippedWithoutReason = FALSE
    /\ passedWhileChoosing = FALSE
    /\ roundLimit = MaxRounds
    /\ resumes = 0
    /\ justResumed = "no"
    /\ waitingAfterFailing = {}
    /\ everChoseToWait = {}
    /\ someoneChose = FALSE
    /\ gaveUpWithinOneRound = FALSE
    /\ stillSkippedAfterResuming = FALSE
    /\ refused = {}
    /\ closedWithTurnLeft = FALSE

StopBetweenRounds ==
    /\ phase = "between"
    /\ worldEnded \/ givenUp \/ closed >= roundLimit
    /\ phase' = "stopped"
    /\ UNCHANGED <<closed, due, finished, choosing, held, waiting, failures, streak, streakRounds,
                   givenUp, addressed, worldEnded, nextObservation, wakes, calls, passedOn,
                   calledPending, callMissed, wokenPending, wakeMissed, skippedFree, uncalledTurn,
                   restLeft, restCutShort, unableTurn, restReason, skippedWithoutReason, passedWhileChoosing, resuming,
                   refusal>>

OpenRound ==
    /\ phase = "between"
    /\ ~worldEnded /\ ~givenUp /\ closed < roundLimit
    /\ \E r \in [People -> Readiness] :
        LET woken == [p \in People |-> IF waiting[p] # NotWaiting /\ Current - waiting[p] > WakeAfter
                                       THEN NotWaiting ELSE waiting[p]]
            d == {p \in People : (r[p] = "free" /\ woken[p] = NotWaiting) \/ (r[p] = "middle" /\ p \in addressed)}
        IN /\ waiting' = woken
           /\ due' = d
           /\ choosing' = d
           /\ addressed' = addressed \cap d
           /\ callMissed' = (callMissed \/ \E p \in calledPending : r[p] = "middle" /\ p \notin d)
           /\ wakeMissed' = (wakeMissed \/ \E p \in wokenPending : r[p] = "free" /\ p \notin d)
           /\ uncalledTurn' = (uncalledTurn \/ \E p \in d : r[p] = "middle" /\ p \notin calledPending)
           /\ restCutShort' = (restCutShort \/ \E p \in d : r[p] = "free" /\ restLeft[p] > 0)
           /\ restLeft' = [p \in People |-> IF p \notin d /\ restLeft[p] > 0 THEN restLeft[p] - 1 ELSE restLeft[p]]
           /\ unableTurn' = (unableTurn \/ \E p \in d : r[p] = "unable")
           /\ skippedWithoutReason' = (skippedWithoutReason \/ \E p \in People \ d : r[p] = "free" /\ p \notin restReason)
           /\ restReason' = restReason \ {p \in d : r[p] = "free"}
           /\ skippedFree' = [p \in People |-> IF r[p] = "free" /\ p \notin d THEN skippedFree[p] + 1 ELSE 0]
           /\ waitingAfterFailing' = {p \in waitingAfterFailing : woken[p] # NotWaiting}
           /\ stillSkippedAfterResuming' = (stillSkippedAfterResuming
                                             \/ (justResumed \in GivenUpBeforeResuming
                                                 /\ \E p \in People \ d : r[p] = "free" /\ p \notin everChoseToWait))
    /\ justResumed' = IF justResumed = "after giving up" THEN "first round after giving up" ELSE "no"
    /\ someoneChose' = FALSE
    /\ finished' = {}
    /\ held' = [p \in People |-> {}]
    /\ calledPending' = {}
    /\ wokenPending' = {}
    /\ phase' = "open"
    /\ UNCHANGED <<closed, failures, streak, streakRounds, givenUp, worldEnded, nextObservation,
                   wakes, calls, passedOn, passedWhileChoosing, roundLimit, resumes, everChoseToWait,
                   gaveUpWithinOneRound, refusal>>

TakeTurn ==
    /\ phase = "open"
    /\ \E p \in choosing, outcome \in Outcomes, ended \in BOOLEAN,
          emit \in BOOLEAN, q \in People, wk \in BOOLEAN, cl \in BOOLEAN :
        /\ AtOnce \/ p = FirstRemaining
        /\ emit => (outcome \in {"acted", "waited"} /\ nextObservation <= MaxObservations)
        /\ ended => outcome \in {"acted", "waited"}
        /\ ~emit => (q = p /\ ~wk /\ ~cl)
        /\ LET o == nextObservation
               ch == choosing \ {p}
               wakes1 == IF emit THEN [wakes EXCEPT ![o] = wk] ELSE wakes
               calls1 == IF emit THEN [calls EXCEPT ![o] = cl] ELSE calls
               isHeld == emit /\ q \in ch
               passedNow == emit /\ ~isHeld
               held1 == IF isHeld THEN [held EXCEPT ![q] = @ \cup {o}] ELSE held
               passed1 == IF passedNow THEN [passedOn EXCEPT ![o] = 1] ELSE passedOn
               waiting1 == IF passedNow /\ wk THEN [waiting EXCEPT ![q] = NotWaiting] ELSE waiting
               addressed1 == IF passedNow /\ cl THEN addressed \cup {q} ELSE addressed
               tooLateForThisTurn == emit /\ q # p
               failedCount == IF outcome = "failed" THEN failures[p] + 1 ELSE 0
               waitsAfterFailing == outcome = "failed" /\ failedCount >= FailuresBeforeWaiting
               waiting2 == IF outcome = "waited" \/ waitsAfterFailing THEN [waiting1 EXCEPT ![p] = Current]
                           ELSE waiting1
               streak1 == IF outcome = "failed" THEN streak + 1 ELSE 0
               rounds1 == IF outcome = "failed" THEN streakRounds \cup {Current} ELSE {}
               givenUp1 == givenUp \/ (outcome = "failed" /\ streak1 >= FailuresToGiveUp
                                       /\ Cardinality(rounds1) >= RoundsToGiveUp)
               mine == held1[p]
               mineWakes == \E x \in mine : wakes1[x]
               mineCalls == \E x \in mine : calls1[x]
           IN /\ nextObservation' = IF emit THEN o + 1 ELSE nextObservation
              /\ wakes' = wakes1
              /\ calls' = calls1
              /\ finished' = finished \cup {p}
              /\ choosing' = ch
              /\ held' = [held1 EXCEPT ![p] = {}]
              /\ passedOn' = [x \in Observations |-> IF x \in mine THEN passed1[x] + 1 ELSE passed1[x]]
              /\ waiting' = IF mineWakes THEN [waiting2 EXCEPT ![p] = NotWaiting] ELSE waiting2
              /\ addressed' = IF mineCalls THEN (addressed1 \ {p}) \cup {p} ELSE addressed1 \ {p}
              /\ calledPending' = IF tooLateForThisTurn /\ cl THEN calledPending \cup {q} ELSE calledPending
              /\ wokenPending' = IF tooLateForThisTurn /\ wk THEN wokenPending \cup {q} ELSE wokenPending
              /\ passedWhileChoosing' = (passedWhileChoosing \/ (emit /\ q \in choosing \ {p} /\ passedOn'[o] > 0)
                                        \/ \E x \in choosing \ {p} : ~(held[x] \subseteq held'[x]))
              /\ restReason' = IF outcome \in {"waited", "failed"} THEN restReason \cup {p} ELSE restReason
              /\ restLeft' = [x \in People |->
                    IF x = p THEN (IF outcome = "waited" /\ p \notin wokenPending THEN WakeAfter ELSE 0)
                    ELSE IF x = q /\ tooLateForThisTurn /\ wk THEN 0 ELSE restLeft[x]]
              /\ failures' = [failures EXCEPT ![p] = IF waitsAfterFailing THEN 0 ELSE failedCount]
              /\ streak' = streak1
              /\ streakRounds' = rounds1
              /\ givenUp' = givenUp1
              /\ worldEnded' = (worldEnded \/ ended)
              /\ phase' = IF worldEnded \/ ended THEN "stopping" ELSE "open"
              /\ waitingAfterFailing' = {x \in (IF waitsAfterFailing THEN waitingAfterFailing \cup {p}
                                                 ELSE IF outcome = "waited" THEN waitingAfterFailing \ {p}
                                                 ELSE waitingAfterFailing) : waiting'[x] # NotWaiting}
              /\ everChoseToWait' = IF MaxResumes > 0 /\ outcome = "waited" THEN everChoseToWait \cup {p}
                                    ELSE everChoseToWait
              /\ someoneChose' = (someoneChose \/ outcome # "failed")
              /\ gaveUpWithinOneRound' = (gaveUpWithinOneRound \/ (givenUp1 /\ ~givenUp
                                           /\ (someoneChose \/ justResumed \in FirstRoundAfterGivingUp)))
    /\ UNCHANGED <<closed, due, callMissed, wakeMissed, skippedFree, uncalledTurn,
                   restCutShort, unableTurn, skippedWithoutReason, roundLimit, resumes, justResumed,
                   stillSkippedAfterResuming, refused, closedWithTurnLeft>>

RefuseTurn ==
    /\ MayRefuse
    /\ phase = "open"
    /\ \E p \in choosing :
        /\ AtOnce \/ p = FirstRemaining
        /\ LET mine == held[p]
           IN /\ choosing' = choosing \ {p}
              /\ refused' = refused \cup {p}
              /\ held' = [held EXCEPT ![p] = {}]
              /\ passedOn' = [x \in Observations |-> IF x \in mine THEN passedOn[x] + 1 ELSE passedOn[x]]
              /\ waiting' = IF \E x \in mine : wakes[x] THEN [waiting EXCEPT ![p] = NotWaiting] ELSE waiting
              /\ addressed' = IF \E x \in mine : calls[x] THEN addressed \cup {p} ELSE addressed
    /\ UNCHANGED <<phase, closed, due, finished, failures, streak, streakRounds,
                   givenUp, worldEnded, nextObservation, wakes, calls,
                   calledPending, callMissed, wokenPending, wakeMissed, skippedFree, uncalledTurn,
                   restLeft, restCutShort, unableTurn, restReason, skippedWithoutReason, passedWhileChoosing, resuming,
                   closedWithTurnLeft>>

StopForRefusal ==
    /\ phase = "open"
    /\ choosing = {}
    /\ refused # {}
    /\ phase' = "stopped"
    /\ UNCHANGED <<closed, due, finished, choosing, held, waiting, failures, streak, streakRounds,
                   givenUp, addressed, worldEnded, nextObservation, wakes, calls, passedOn,
                   calledPending, callMissed, wokenPending, wakeMissed, skippedFree, uncalledTurn,
                   restLeft, restCutShort, unableTurn, restReason, skippedWithoutReason, passedWhileChoosing, resuming,
                   refusal>>

LetEveryoneStopChoosing ==
    /\ phase = "stopping"
    /\ LET heldByAnyone == UNION {held[p] : p \in People}
       IN /\ passedOn' = [o \in Observations |-> IF o \in heldByAnyone THEN passedOn[o] + 1 ELSE passedOn[o]]
          /\ waiting' = [p \in People |-> IF \E o \in held[p] : wakes[o] THEN NotWaiting ELSE waiting[p]]
          /\ addressed' = addressed \cup {p \in People : \E o \in held[p] : calls[o]}
    /\ choosing' = {}
    /\ held' = [p \in People |-> {}]
    /\ passedWhileChoosing' = (passedWhileChoosing \/ \E p \in choosing' : held[p] # held'[p])
    /\ phase' = "stopped"
    /\ UNCHANGED <<closed, due, finished, failures, streak, streakRounds,
                   givenUp, worldEnded, nextObservation, wakes, calls,
                   calledPending, callMissed, wokenPending, wakeMissed, skippedFree, uncalledTurn,
                   restLeft, restCutShort, unableTurn, restReason, skippedWithoutReason, resuming, refusal>>

CloseRound ==
    /\ phase = "open"
    /\ finished = due
    /\ \E ended \in BOOLEAN, emit \in BOOLEAN, q \in People, wk \in BOOLEAN, cl \in BOOLEAN :
        /\ emit => nextObservation <= MaxObservations
        /\ ~emit => (q = (CHOOSE x \in People : TRUE) /\ ~wk /\ ~cl)
        /\ LET o == nextObservation
           IN /\ nextObservation' = IF emit THEN o + 1 ELSE nextObservation
              /\ wakes' = IF emit THEN [wakes EXCEPT ![o] = wk] ELSE wakes
              /\ calls' = IF emit THEN [calls EXCEPT ![o] = cl] ELSE calls
              /\ passedOn' = IF emit THEN [passedOn EXCEPT ![o] = 1] ELSE passedOn
              /\ waiting' = IF emit /\ wk THEN [waiting EXCEPT ![q] = NotWaiting] ELSE waiting
              /\ addressed' = IF emit /\ cl THEN addressed \cup {q} ELSE addressed
              /\ calledPending' = IF emit /\ cl THEN calledPending \cup {q} ELSE calledPending
              /\ wokenPending' = IF emit /\ wk THEN wokenPending \cup {q} ELSE wokenPending
              /\ restLeft' = IF emit /\ wk THEN [restLeft EXCEPT ![q] = 0] ELSE restLeft
              /\ worldEnded' = (worldEnded \/ ended)
    /\ closed' = closed + 1
    /\ closedWithTurnLeft' = (closedWithTurnLeft \/ due \ finished # {})
    /\ phase' = "between"
    /\ UNCHANGED <<due, finished, choosing, held, failures, streak, streakRounds,
                   givenUp, callMissed, wakeMissed, skippedFree, uncalledTurn,
                   restCutShort, unableTurn, restReason, skippedWithoutReason, passedWhileChoosing, resuming,
                   refused>>

Resume ==
    /\ phase = "stopped"
    /\ ~worldEnded
    /\ resumes < MaxResumes
    /\ phase' = IF refused # {} THEN "open" ELSE "between"
    /\ choosing' = IF refused # {} THEN refused ELSE choosing
    /\ refused' = {}
    /\ calledPending' = calledPending \ refused
    /\ wokenPending' = wokenPending \ refused
    /\ resumes' = resumes + 1
    /\ roundLimit' = closed + MaxRounds
    /\ justResumed' = IF refused # {} THEN (IF givenUp THEN "into the open round after giving up" ELSE "into the open round")
                      ELSE IF givenUp THEN "after giving up" ELSE "after the limit"
    /\ givenUp' = FALSE
    /\ streak' = IF givenUp THEN 0 ELSE streak
    /\ streakRounds' = IF givenUp THEN {} ELSE streakRounds
    /\ failures' = IF givenUp THEN [p \in People |-> 0] ELSE failures
    /\ waiting' = [p \in People |-> IF givenUp /\ p \in waitingAfterFailing THEN NotWaiting ELSE waiting[p]]
    /\ waitingAfterFailing' = IF givenUp THEN {} ELSE waitingAfterFailing
    /\ UNCHANGED <<closed, due, finished, held, addressed, worldEnded, nextObservation, wakes, calls,
                   passedOn, callMissed, wakeMissed, skippedFree,
                   uncalledTurn, restLeft, restCutShort, unableTurn, restReason, skippedWithoutReason,
                   passedWhileChoosing, everChoseToWait, someoneChose, gaveUpWithinOneRound, stillSkippedAfterResuming,
                   closedWithTurnLeft>>

Done ==
    /\ phase = "stopped"
    /\ UNCHANGED vars

Next == StopBetweenRounds \/ OpenRound \/ TakeTurn \/ RefuseTurn \/ StopForRefusal \/ LetEveryoneStopChoosing
        \/ CloseRound \/ Resume \/ Done

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ phase \in {"between", "open", "stopping", "stopped"}
    /\ finished \subseteq due
    /\ choosing \subseteq due \ finished
    /\ refused \subseteq due \ finished
    /\ refused \cap choosing = {}
    /\ closed <= roundLimit

NoObservationPassedTwice == \A o \in Observations : passedOn[o] <= 1

EveryObservationIsPassedOrHeld ==
    \A o \in 1..(nextObservation - 1) : passedOn[o] >= 1 \/ \E p \in People : o \in held[p]

NothingHeldBetweenRounds == phase = "between" => \A p \in People : held[p] = {}

WaitingIsBounded == \A p \in People : skippedFree[p] <= WakeAfter

CallGivesTheNextTurn == ~callMissed

WakingGivesTheNextTurn == ~wakeMissed

RestEndsOnlyForAReason == ~restCutShort

FreePeopleAreSkippedOnlyForAReason == ~skippedWithoutReason

NothingIsPassedWhileChoosing == ~passedWhileChoosing

NoRoundAfterTheWorldEnds == worldEnded => phase # "open"

UnablePeopleGetNoTurn == ~unableTurn

MiddleTurnOnlyWhenCalled == ~uncalledTurn

NothingHeldWhenStopped == phase = "stopped" => \A p \in People : held[p] = {}

OnlyTheWorldEndingStopsMidRound == phase = "stopping" => worldEnded

NobodyGivesUpWithinOneRound == ~gaveUpWithinOneRound

ResumedPlayDoesNotStopAtOnce == phase = "stopped" => justResumed \notin {"after giving up", "after the limit"}

RoundLeftOpenOnlyForAReason == phase = "stopped" /\ finished # due => worldEnded \/ refused # {}

NoTimePassesWithTurnsLeft == ~closedWithTurnLeft

EveryoneWhoOnlyFailedActsAfterResuming == ~stillSkippedAfterResuming

EndedWorldIsNotResumed == justResumed \in {"after giving up", "after the limit"} => ~worldEnded
====
