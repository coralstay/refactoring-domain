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

// Boundary invariant: linked entities share the same owner boundary.
assert LinksStayWithinOwner {
  all e1, e2: Entity | e2 in e1.links => e1.owner = e2.owner
}

check LinksStayWithinOwner for 5
