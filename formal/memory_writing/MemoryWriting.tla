---- MODULE MemoryWriting ----
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS FOLD, MaxTurn, MaxPending, MaxRestarts, LeaveWaitMayRunOut, ObservationsAhead

RECENT == 2 * FOLD
OVERDUE == FOLD
FORCED == RECENT + 2 * FOLD
Turns == 1..MaxTurn
Kinds == {"action", "observation"}
Experiences == Turns \X Kinds
None == 0

VARIABLES
    turn, mem, recentFrom, awaitedUntil, awaitedSince, latestBackstory, writtenUntil,
    episodes, counted, pending, ready, phase, restarts, occurred, writtenSpans

vars == <<turn, mem, recentFrom, awaitedUntil, awaitedSince, latestBackstory, writtenUntil,
          episodes, counted, pending, ready, phase, restarts, occurred, writtenSpans>>

Max(a, b) == IF a >= b THEN a ELSE b
MaxOf(S) == CHOOSE x \in S : \A y \in S : y <= x
Job(k, f, u, m) == [kind |-> k, from |-> f, until |-> u, material |-> m]
Span(f, u) == f..u
Write(S) == [e \in Experiences |-> IF e \in S THEN episodes[e] + 1 ELSE episodes[e]]
LostWith(j) == IF j.kind = "episodes" THEN counted \cup j.material ELSE counted

Init ==
    /\ turn = 0
    /\ mem = {}
    /\ recentFrom = 1
    /\ awaitedUntil = None
    /\ awaitedSince = 0
    /\ latestBackstory = None
    /\ writtenUntil = None
    /\ episodes = [e \in Experiences |-> 0]
    /\ counted = {}
    /\ pending = <<>>
    /\ ready = <<>>
    /\ phase = "play"
    /\ restarts = 0
    /\ occurred = {}
    /\ writtenSpans = {}

Submit(js) ==
    IF Len(js) = 0 THEN <<pending, counted>>
    ELSE
        LET a1 == Len(pending) + Len(ready) < MaxPending
            p1 == IF a1 THEN Append(pending, js[1]) ELSE pending
            c1 == IF a1 THEN counted ELSE LostWith(js[1])
        IN IF Len(js) = 1 THEN <<p1, c1>>
           ELSE
               LET a2 == Len(p1) + Len(ready) < MaxPending
               IN <<IF a2 THEN Append(p1, js[2]) ELSE p1,
                    IF a2 THEN c1 ELSE IF js[2].kind = "episodes" THEN c1 \cup js[2].material ELSE c1>>

EndTurn(t, m0) ==
    LET size == t - recentFrom + 1
        forced == size >= FORCED
        fu == recentFrom + FOLD - 1
        m1 == IF forced THEN {x \in m0 : x[1] > fu} ELSE m0
        rf1 == IF forced THEN Max(recentFrom, fu + 1) ELSE recentFrom
        aw1 == IF forced /\ awaitedUntil # None /\ awaitedUntil <= fu THEN None ELSE awaitedUntil
        filled == aw1 = None /\ size >= RECENT
        overdue == aw1 # None /\ t - awaitedSince >= OVERDUE
        u == IF filled THEN rf1 + FOLD - 1 ELSE aw1
        from == IF Max(rf1, writtenUntil + 1) <= u THEN Max(rf1, writtenUntil + 1) ELSE u
        backstory == Job("backstory", from, u, {x \in m1 : x[1] <= u})
        eps == Job("episodes", from, u, {x \in m1 : x[1] <= u /\ x[1] > writtenUntil})
        jobs == IF filled THEN <<backstory, eps>> ELSE IF overdue THEN <<backstory>> ELSE <<>>
        submitted == Submit(jobs)
    IN /\ turn' = t
       /\ mem' = m1
       /\ recentFrom' = rf1
       /\ awaitedUntil' = IF filled THEN u ELSE aw1
       /\ awaitedSince' = IF filled \/ overdue THEN t ELSE awaitedSince
       /\ pending' = submitted[1]
       /\ counted' = submitted[2]
       /\ UNCHANGED <<latestBackstory, writtenUntil, episodes, ready, phase, restarts, writtenSpans>>

TakeTurn ==
    /\ phase = "play"
    /\ turn < MaxTurn
    /\ occurred' = occurred \cup {<<turn + 1, "action">>}
    /\ EndTurn(turn + 1, mem \cup {<<turn + 1, "action">>})

PerceiveNext ==
    /\ phase = "play"
    /\ ObservationsAhead
    /\ turn < MaxTurn
    /\ turn + 1 >= recentFrom
    /\ mem' = mem \cup {<<turn + 1, "observation">>}
    /\ occurred' = occurred \cup {<<turn + 1, "observation">>}
    /\ UNCHANGED <<turn, recentFrom, awaitedUntil, awaitedSince, latestBackstory, writtenUntil,
                   episodes, counted, pending, ready, phase, restarts, writtenSpans>>

TurnWithoutMove ==
    /\ phase = "play"
    /\ UNCHANGED occurred
    /\ EndTurn(turn, mem)

RunJob ==
    /\ pending # <<>>
    /\ phase \notin {"stopping", "shutting", "done"}
    /\ ready' = Append(ready, Head(pending))
    /\ pending' = Tail(pending)
    /\ UNCHANGED <<turn, mem, recentFrom, awaitedUntil, awaitedSince, latestBackstory, writtenUntil,
                   episodes, counted, phase, restarts, occurred, writtenSpans>>

FailJob ==
    /\ pending # <<>>
    /\ phase \notin {"stopping", "shutting", "done"}
    /\ pending' = Tail(pending)
    /\ counted' = LostWith(Head(pending))
    /\ UNCHANGED <<turn, mem, recentFrom, awaitedUntil, awaitedSince, latestBackstory, writtenUntil,
                   episodes, ready, phase, restarts, occurred, writtenSpans>>

ApplyBackstory(j) ==
    IF latestBackstory # None /\ j.until <= latestBackstory
    THEN UNCHANGED <<mem, recentFrom, awaitedUntil, latestBackstory>>
    ELSE LET rf == Max(recentFrom, j.until + 1)
         IN /\ latestBackstory' = j.until
            /\ awaitedUntil' = IF awaitedUntil # None /\ j.until >= awaitedUntil THEN None ELSE awaitedUntil
            /\ recentFrom' = rf
            /\ mem' = {x \in mem : x[1] >= rf}

ApplyEpisodes(j) ==
    IF Span(j.from, j.until) \cap writtenSpans # {}
    THEN UNCHANGED <<episodes, writtenUntil, writtenSpans>>
    ELSE /\ episodes' = Write(j.material)
         /\ writtenUntil' = Max(writtenUntil, j.until)
         /\ writtenSpans' = writtenSpans \cup Span(j.from, j.until)

ApplyResult ==
    /\ ready # <<>>
    /\ phase \in {"play", "leaving", "stopping", "shutting"}
    /\ ready' = Tail(ready)
    /\ IF Head(ready).kind = "backstory"
       THEN ApplyBackstory(Head(ready)) /\ UNCHANGED <<episodes, writtenUntil, writtenSpans>>
       ELSE ApplyEpisodes(Head(ready)) /\ UNCHANGED <<mem, recentFrom, awaitedUntil, latestBackstory>>
    /\ UNCHANGED <<turn, awaitedSince, counted, pending, phase, restarts, occurred>>

StartLeaving ==
    /\ phase = "play"
    /\ phase' = "leaving"
    /\ UNCHANGED <<turn, mem, recentFrom, awaitedUntil, awaitedSince, latestBackstory, writtenUntil,
                   episodes, counted, pending, ready, restarts, occurred, writtenSpans>>

WriteOnLeaving ==
    /\ phase = "leaving"
    /\ ready = <<>>
    /\ LeaveWaitMayRunOut \/ pending = <<>>
    /\ LET rest == {x \in mem : x[1] > writtenUntil}
       IN /\ episodes' = Write(rest)
          /\ writtenUntil' = IF rest = {} THEN writtenUntil ELSE Max(writtenUntil, MaxOf({x[1] : x \in mem}))
          /\ writtenSpans' = IF rest = {} THEN writtenSpans ELSE writtenSpans \cup Span(Max(recentFrom, writtenUntil + 1), MaxOf({x[1] : x \in mem}))
    /\ phase' = "left"
    /\ UNCHANGED <<turn, mem, recentFrom, awaitedUntil, awaitedSince, latestBackstory,
                   counted, pending, ready, restarts, occurred>>

FailOnLeaving ==
    /\ phase = "leaving"
    /\ ready = <<>>
    /\ LeaveWaitMayRunOut \/ pending = <<>>
    /\ phase' = "left"
    /\ UNCHANGED <<turn, mem, recentFrom, awaitedUntil, awaitedSince, latestBackstory, writtenUntil,
                   episodes, counted, pending, ready, restarts, occurred, writtenSpans>>

DropUnfinished(next) ==
    /\ pending' = <<>>
    /\ counted' = counted \cup UNION {pending[i].material : i \in {k \in 1..Len(pending) : pending[k].kind = "episodes"}}
    /\ phase' = next
    /\ UNCHANGED <<turn, mem, recentFrom, awaitedUntil, awaitedSince, latestBackstory, writtenUntil,
                   episodes, ready, restarts, occurred, writtenSpans>>

Interrupt ==
    /\ phase = "play"
    /\ restarts < MaxRestarts
    /\ DropUnfinished("stopping")

Resume ==
    /\ phase = "stopping"
    /\ ready = <<>>
    /\ phase' = "play"
    /\ restarts' = restarts + 1
    /\ UNCHANGED <<turn, mem, recentFrom, awaitedUntil, awaitedSince, latestBackstory, writtenUntil,
                   episodes, counted, pending, ready, occurred, writtenSpans>>

ShutDown ==
    /\ phase = "left"
    /\ DropUnfinished("shutting")

Finish ==
    /\ phase = "shutting"
    /\ ready = <<>>
    /\ phase' = "done"
    /\ UNCHANGED <<turn, mem, recentFrom, awaitedUntil, awaitedSince, latestBackstory, writtenUntil,
                   episodes, counted, pending, ready, restarts, occurred, writtenSpans>>

Reenter ==
    /\ phase = "done"
    /\ restarts < MaxRestarts
    /\ phase' = "play"
    /\ restarts' = restarts + 1
    /\ turn' = IF writtenUntil > turn THEN turn + 1 ELSE turn
    /\ UNCHANGED <<mem, recentFrom, awaitedUntil, awaitedSince, latestBackstory, writtenUntil,
                   episodes, counted, pending, ready, occurred, writtenSpans>>

Done ==
    /\ phase = "done"
    /\ UNCHANGED vars

Next ==
    \/ TakeTurn \/ PerceiveNext \/ TurnWithoutMove
    \/ RunJob \/ FailJob \/ ApplyResult
    \/ StartLeaving \/ WriteOnLeaving \/ FailOnLeaving
    \/ Interrupt \/ Resume \/ ShutDown \/ Finish \/ Reenter \/ Done

Spec == Init /\ [][Next]_vars

InFlight(t) ==
    \/ \E i \in 1..Len(pending) : pending[i].kind = "episodes" /\ t \in pending[i].material
    \/ \E i \in 1..Len(ready) : ready[i].kind = "episodes" /\ t \in ready[i].material

Kept(t) ==
    \/ episodes[t] >= 1
    \/ t \in counted
    \/ InFlight(t)
    \/ t \in mem /\ t[1] > writtenUntil

NoSilentLoss == \A t \in occurred : Kept(t)

NoEpisodeWrittenTwice == \A e \in Experiences : episodes[e] <= 1

TypeOK ==
    /\ turn \in 0..MaxTurn
    /\ mem \subseteq Experiences
    /\ phase \in {"play", "leaving", "left", "stopping", "shutting", "done"}
    /\ Len(pending) + Len(ready) <= MaxPending
====
