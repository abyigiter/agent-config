---
name: lean-tests
description: >-
  Few, sharp tests. Use whenever writing, adding, or reviewing tests: implement
  and debug workers, test-gap, add-test review items, regression tests. Test only
  behavior the code clearly defines, one case per real branch or rule, no
  speculative edge cases, nothing for trivial or framework code. Do not use for
  choosing which checks to run (workflow-panes checks rule) or for browser
  verification (/verify).
---

# Lean tests

Every case is code someone reads, runs and keeps green. Write the fewest tests that would fail if the logic broke.

## Test

- Behavior the code clearly defines: a business rule, a calculation, a branch, a parse or transform, an error a caller depends on.
- A bug fix: one regression case that fails without the fix.
- Through the real public API of the unit, not its internals.

## Don't test

- Code that is obviously right on reading: getters, setters, struct literals, one-line delegation, constants, constructors that only assign, config wiring.
- The language, stdlib, framework or a library: JSON tags round-tripping, the ORM saving, the router routing, React rendering a prop.
- Generated code (RIDL, protobuf, sqlc), types, mocks.
- Behavior the code doesn't define: invented edge cases, inputs no caller passes, nil checks for values that cannot be nil.
- The same branch twice with different values.

## How many

- One case per distinct branch or rule: the happy path plus the failures that matter. Usually 1-4 cases. Past 6, have a reason.
- Merge cases that hit the same branch.
- One test function per subject, cases as a table or subtests (Go: one `TestX` with `t.Run`).
- No new helpers, fixtures, builders or mocks unless 3+ cases need them. Real values over mocks; fakes only at I/O edges (clock, network, a DB the repo already has a harness for).
- Assert the outcome that matters, not every field.
- Leave existing tests alone unless asked; add a case only for a new branch.

## Review

A test gap is a finding only if the behavior is in "Test", is new or changed in this diff, and nothing covers it. Not findings: "getter has no test", more cases for a branch that already has one, and tests for removed or deleted code (a PR that removes a feature needs no test that it is gone). Ask for the one test that fails if the logic breaks, not a list. Review the existing tests the diff touches too: flag one that asserts nothing real (only that a mock was called, only a struct literal) as should fix.
