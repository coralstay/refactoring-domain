// Universal Alloy 6 relational domain model skeleton.
// Check structural entity relationships, multiplicity, ownership, and boundary invariants.

sig Entity {
  owner: one Owner,
  links: set Entity
}

sig Owner {}

// Structural invariant: no self-referential link cycles.
fact NoSelfLink {
  no e: Entity | e in e.^links
}

// Boundary rule: direct links stay within the same owner boundary.
// Remove this fact to observe an immediate SAT counterexample on TransitiveLinksStayWithinOwner.
fact DirectLinksWithinOwner {
  all e1, e2: Entity | e2 in e1.links => e1.owner = e2.owner
}

// Boundary invariant: transitive link chains never cross owner boundaries.
assert TransitiveLinksStayWithinOwner {
  all e1, e2: Entity | e2 in e1.^links => e1.owner = e2.owner
}

check TransitiveLinksStayWithinOwner for 5
