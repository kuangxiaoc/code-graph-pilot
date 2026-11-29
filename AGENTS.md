# Repository Guidelines

## Current scope

- Read `CONSTRAINTS.md`, ADR 0006, and the Gate A spec before changing code.
- The active runtime is `mini-SWE-agent` with the SWE-bench evaluation contract.
- Do not introduce LangGraph, SWEGemma, or the ADK competition stack into the new runtime.
- Treat local `archive/` as read-only historical material. It is Git-ignored and is not a
  repository deliverable. Copy a component out of it only when a current spec explicitly
  requires it.

## Working rules

- State assumptions before implementation.
- Keep the first solution minimal; do not add speculative abstractions.
- Make surgical changes and match the style of the files being edited.
- Every change must map to a current request or acceptance criterion.
- Preserve user changes and ignored local state.
- All automated tests must remain offline by default.

## Evidence

- Gate A evidence comes from an isolated run, final patch, clean verification container, and
  replayable trace.
- The Agent's own test output does not replace independent verification.
- Do not weaken tests, assertions, metric denominators, or `CONSTRAINTS.md` to obtain PASS.

## Archive

- Local archive source: `archive/2026-11-04-code-graph-pilot/`.
- Local integrity data: `archive/2026-11-04-code-graph-pilot/SHA256SUMS`.
- Durable repository history: commit `b3ba14a` and earlier Git history.
- Historical local `.env` and `traces/` are intentionally excluded because they contain
  machine-local or user data.
