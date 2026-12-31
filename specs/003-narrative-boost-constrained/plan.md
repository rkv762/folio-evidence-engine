# Implementation Plan: Same-Document-Constrained Narrative Boosting for mdna_extract and us_sec_10k_filing

**Branch**: `003-narrative-boost-constrained` | **Date**: 2026-12-31 | **Spec**: [spec.md](./spec.md)

## Summary

Narrow `PineconeStore.search(mode="narrative_boosted")`'s existing (not-promoted) boost rule from
`002-metadata-based-retrieval` so a narrative candidate can only be boosted above a competing table
candidate when both share the same `filename` — the exact fix the HELDOUT-009 regression showed was
missing. Extend the same-filing-constrained mode's evaluation to `us_sec_10k_filing`. Research
(research.md Unknown 1) found that `us_sec_10k_filing`'s production data already carries `chunk_type`
metadata — it was ingested *after* `002` merged the unconditional computation — so no re-ingestion or
new metadata code is needed for either class; the only new code is the comparator change in
`store.py`. Run `folio evaluate` (golden) and `folio evaluate --held-out` against both the current
baseline and the constrained mode, for both classes independently, and record the result —
including a negative one, independently per class — as a new numbered entry in
`EVALUATION_FINDINGS.md`. Promotion of the constrained mode as either class's default is a separate,
later decision per class, gated on that class's own SC-003/SC-004 both holding.

## Technical Context

**Language/Version**: Python 3.11 (matches the rest of `src/folio/`)

**Primary Dependencies**: Pinecone Python SDK (already a dependency, `PineconeStore` in
`src/folio/store.py`); Python's own `functools.cmp_to_key` (standard library) for the pairwise
comparator (research.md Unknown 2). No new third-party dependency is introduced.

**Storage**: Pinecone (existing production indexes, `mdna_extract_v1` and `us_sec_10k_filing_v1`
namespaces) — no new metadata field, no re-ingestion (research.md Unknown 1). Local SQLite
(`run_history.py`) is unaffected.

**Testing**: pytest (existing `tests/` suite). `tests/test_store.py` already has a
`FakePineconeIndex`-style fixture and three `narrative_boosted`-specific tests from `002`
(`test_narrative_boosted_promotes_a_close_scoring_narrative_candidate`,
`test_narrative_boosted_does_not_displace_a_clearly_winning_table_candidate`,
`test_narrative_boosted_fetches_a_wider_pool_and_returns_exactly_top_k`) — this feature adds
same-filing-specific cases to that same file and pattern, including a regression test that
reproduces HELDOUT-009's exact shape (a close-scoring narrative candidate from a *different*
filename that must NOT be promoted).

**Target Platform**: Same as the rest of the project — local CLI (`folio` command), Python 3.11+.

**Project Type**: Single project (existing `src/folio/` package + `tests/`) — no web/mobile split.

**Performance Goals**: Not a performance-sensitive change — an offline evaluation experiment, not a
user-facing latency path. The comparator-based sort is still O(n log n) over the same
`top_k * CANDIDATE_MULTIPLIER` candidate pool `002` already fetches; no new Pinecone calls are added.

**Constraints**: Must not alter any already-embedded vector's values or the `fixed` mode's behavior
(spec.md FR-001, FR-009) — enforced by scoping every code change to the `narrative_boosted` branch of
`search()` only. Must never let the boost be the deciding factor between candidates from different
filenames (spec.md FR-001's core requirement, SC-002's regression test).

**Scale/Scope**: `mdna_extract`'s five filings (30Q golden / 20Q held-out) and `us_sec_10k_filing`'s
four filings (11Q golden / 16Q held-out) — the same filings and question sets already used for each
class's existing evaluation. No new filings, no new document classes.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design below.*

- **Principle II (Empirical Parsing & Chunking Decisions)** — N/A directly (no parser or
  chunking-strategy change for either class); the *retrieval* decision this feature makes is gated
  by Principle IX below, which plays the equivalent role for retrieval-mechanism choices, exactly as
  `002` was.
- **Principle III (Idempotent, Auditable Pipeline)** — PASS. No ingestion changes at all for this
  feature (research.md Unknown 1) — the comparator change touches only `search()`, a read path with
  no persisted state to keep idempotent.
- **Principle IV (Separation of Concerns in Storage)** — PASS. No new storage location; the
  comparator reads existing metadata fields (`chunk_type`, `filename`) already on every candidate
  `search()` fetches today.
- **Principle VI (Human-in-the-Loop for Uncertain Extractions)** — PASS, N/A. No new extraction or
  confidence estimate is introduced; `filename` is an already-complete, non-nullable field
  (`validate_records_complete` in `store.py` already enforces a non-blank filename on every record),
  so the "missing `source_document`" edge case in spec.md is a defensive fail-closed check, not a
  real gap expected in practice.
- **Principle VIII (Classify Before Configuring)** — PASS, N/A. No document classification logic is
  touched; both classes' existing, already-approved per-class configurations (parser, chunking
  strategy, enrichment) are completely unchanged by this feature.
- **Principle IX (Fair, Pre-Registered Experiments)** — PASS, by design, for both classes
  independently: one variable changes per class (the retrieval mode: existing `fixed` vs. the
  same-filing-constrained `narrative_boosted`), while embedding model, chunking strategy, parser, and
  the underlying chunk text/embeddings (confirmed unchanged by research.md Unknown 1) are all held
  fixed. The same scoring rubric (Hit Rate@3/source accuracy/evidence completeness, strict scoring)
  already used for every prior experiment in this project is reused, not invented for this one. The
  held-out set is used as the final check for both classes, exactly as Principle IX requires. Losing
  results are reported per class regardless of outcome (spec.md FR-008, SC-005) — and per spec.md
  User Story 3, one class's loss is never allowed to suppress or qualify the other class's reported
  win.
- **Principle X (Spec-First Development)** — gate for *this plan itself*: no code in `src/folio/` or
  `tests/` is touched until `spec.md` and this `plan.md` are both reviewed and explicitly approved.

No violations requiring justification — Complexity Tracking is empty.

## Project Structure

### Documentation (this feature)

```text
specs/003-narrative-boost-constrained/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
└── tasks.md             # Phase 2 output (/speckit-tasks — not created by this plan)
```

No `contracts/` directory: this feature has no external API/UI surface (a Python-internal retrieval-
mode parameter on an existing `PineconeStore.search()` method is not an external contract),
consistent with `002`'s own precedent and this project's type (single internal library/CLI, not a
web service).

### Source Code (repository root)

```text
src/folio/
└── store.py          # narrative_boosted branch of search(): replace the scalar boost-then-sort
                       # with the same-filing pairwise comparator (research.md Unknown 2). No other
                       # file changes -- enrich.py, pipeline.py, and cli.py already support
                       # everything this feature needs (research.md Unknowns 1, 4).

tests/
└── test_store.py     # add same-filing-specific cases to the existing narrative_boosted test group:
                       #   - a HELDOUT-009-shaped regression case (close-scoring narrative candidate,
                       #     different filename, must NOT be promoted)
                       #   - a same-filename case confirming today's boost behavior (HELDOUT-004-shaped)
                       #     still works unchanged
                       #   - confirmation that mode="fixed" is provably unaffected by this change

experiments/04_evaluate/
└── EVALUATION_FINDINGS.md   # new numbered entry recording both classes' real, independent results
```

**Structure Decision**: Reuses the existing single-project layout (`src/folio/` + `tests/` +
`experiments/04_evaluate/`) exactly as `001-folio-evidence-pipeline` and `002-metadata-based-
retrieval` already established — no new top-level directories, no new project type, and (per
research.md) a smaller code footprint than `002` itself since no ingestion-path changes are needed.

## Complexity Tracking

*No violations — table intentionally left empty.*

## Post-Design Constitution Re-check

Phase 0 (`research.md`) and Phase 1 (`data-model.md`, `quickstart.md`) design did not introduce
anything the initial Constitution Check above didn't already account for. If anything, Phase 0's
finding (no ingestion/metadata work needed) *reduces* this feature's footprint relative to the
initial estimate — no new storage location, no new third-party dependency, no change to the embedded
text or embedding model for either class, and `quickstart.md`'s Steps 1–2 explicitly hold every
other variable fixed between the baseline and constrained-boost runs, per class. Principle IX's gate
still passes for both classes independently; no new violations to justify.
