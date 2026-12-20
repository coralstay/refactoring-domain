---- MODULE spec ----
(* Universal domain state-transition specification skeleton for TLC / Apalache. *)
EXTENDS Integers, Sequences

CONSTANTS MaxSteps

VARIABLES state, step

States == {"INIT", "ACTIVE", "DONE", "CANCELLED"}

TypeOK ==
    /\ state \in States
    /\ step \in 0..MaxSteps

Init ==
    /\ state = "INIT"
    /\ step = 0

Activate ==
    /\ state = "INIT"
    /\ step < MaxSteps
    /\ state' = "ACTIVE"
    /\ step' = step + 1

Complete ==
    /\ state = "ACTIVE"
    /\ step < MaxSteps
    /\ state' = "DONE"
    /\ step' = step + 1

Cancel ==
    /\ state = "ACTIVE"
    /\ step < MaxSteps
    /\ state' = "CANCELLED"
    /\ step' = step + 1

Next == Activate \/ Complete \/ Cancel

Spec == Init /\ [][Next]_<<state, step>>

(* Safety action property: terminal states never regress back to INIT or ACTIVE. *)
NoRegressAction ==
    state \in {"DONE", "CANCELLED"} => state' = state

TerminalNoRegress ==
    [][NoRegressAction]_<<state, step>>
====
