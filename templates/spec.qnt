// Universal domain state-transition specification skeleton for Quint.
// Check offline with:
//   quint typecheck spec.qnt
//   quint run --backend=typescript --main=DomainStateMachine --invariant=inv --max-steps=5 spec.qnt
module DomainStateMachine {
  pure val MAX_STEPS: int = 3
  pure val STATES: Set[str] = Set("INIT", "ACTIVE", "DONE", "CANCELLED")

  var state: str
  var stepCount: int

  action init = all {
    state' = "INIT",
    stepCount' = 0,
  }

  action activate = all {
    state == "INIT",
    stepCount < MAX_STEPS,
    state' = "ACTIVE",
    stepCount' = stepCount + 1,
  }

  action complete = all {
    state == "ACTIVE",
    stepCount < MAX_STEPS,
    state' = "DONE",
    stepCount' = stepCount + 1,
  }

  action cancel = all {
    state == "ACTIVE",
    stepCount < MAX_STEPS,
    state' = "CANCELLED",
    stepCount' = stepCount + 1,
  }

  action stutterTerminal = all {
    state == "DONE" or state == "CANCELLED",
    state' = state,
    stepCount' = stepCount,
  }

  action step = any {
    activate,
    complete,
    cancel,
    stutterTerminal,
  }

  val typeOK: bool = and {
    STATES.contains(state),
    stepCount >= 0,
    stepCount <= MAX_STEPS,
  }

  val terminalStepBound: bool =
    (state == "DONE" or state == "CANCELLED") implies (stepCount >= 2 and stepCount <= MAX_STEPS)

  val inv: bool = typeOK and terminalStepBound
}
