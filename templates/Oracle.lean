-- Universal Lean 4 invariant proof + JSON Lines differential oracle skeleton.
-- Compile with `lake build` and wire binary as `reference_cmd` in .refactoring-domain/config.json.

namespace DomainOracle

structure DomainInput where
  value : Int
  delta : Int
  deriving Repr, BEq

def applyRule (x : DomainInput) : Int :=
  if x.value + x.delta < 0 then 0 else x.value + x.delta

theorem applyRule_nonneg (x : DomainInput) : applyRule x >= 0 := by
  unfold applyRule
  split
  · decide
  · omega

-- Minimal stdin/stdout JSON Lines loop skeleton (replace parser with Lean.Data.Json in Lake project).
partial def loop (stdin : IO.FS.Stream) : IO Unit := do
  let line ← stdin.getLine
  if line.isEmpty then
    pure ()
  else
    IO.println "{\"ok\":true,\"output\":{\"oracle\":\"lean4-skeleton\"}}"
    loop stdin

def main : IO Unit := do
  let stdin ← IO.getStdin
  loop stdin

end DomainOracle

def main : IO Unit := DomainOracle.main
