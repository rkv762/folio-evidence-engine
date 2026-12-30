# Implementation Plan: Metadata-Based Retrieval Boosting for mdna_extract

**Branch**: `002-metadata-based-retrieval` | **Date**: 2026-12-30 | **Spec**: [spec.md](./spec.md)

## Summary

Add a `chunk_type` ("table" / "narrative") metadata label to every `mdna_extract` chunk at ingestion
time, without touching the embedded text itself. Add an explicit, opt-in retrieval mode to
`PineconeStore.search()` that widens the candidate pool and applies a documented, deterministic
score adjustment favoring "narrative" chunks when scores are close to a competing "table" chunk.
Run `folio evaluate` (golden, 30Q) and `folio evaluate --held-out` (20Q) against both the existing
fixed-similarity mode and the new boosted mode, over the same five `mdna_extract` filings already
used for T033, and record the result — including a negative one — as a new numbered entry in
`EVALUATION_FINDINGS.md`. Promotion of the new mode as `mdna_extract`'s default is a separate,
later decision gated on SC-002/SC-003 both holding.

## Technical Context

**Language/Version**: Python 3.11 (matches the rest of `src/folio/`)

**Primary Dependencies**: Pinecone Python SDK (already a dependency, `PineconeStore` in
`src/folio/store.py`); no new dependency is introduced.

**Storage**: Pinecone (existing production index, `mdna_extract_v1` namespace) — the new label is
additional vector metadata, not a new storage system. Local SQLite (`run_history.py`) is unaffected.

**Testing**: pytest (existing `tests/` suite, a `FakeStore`/`FakePineconeIndex`-style fixture pattern
already used in `tests/test_pipeline.py` and `tests/test_store.py` for Pinecone-shaped behavior
without live credentials).

**Target Platform**: Same as the rest of the project — local CLI (`folio` command), Python 3.11+.

**Project Type**: Single project (existing `src/folio/` package + `tests/`) — no web/mobile split.

**Performance Goals**: Not a performance-sensitive change — this is an offline evaluation experiment,
not a user-facing latency path. The new retrieval mode's wider candidate fetch (more than top-3) adds
negligible Pinecone query cost at this project's data volume (hundreds of records per filing).

**Constraints**: Must not alter any already-embedded vector's values (FR-002) — enforced by never
changing what text is passed to `PineconeStore.embed()`. Must not change the behavior of the existing
fixed-similarity path when the new mode isn't explicitly requested (FR-004).

**Scale/Scope**: The same five `mdna_extract` filings and the same 30+20 evaluation questions already
used for T033 (`experiments/04_evaluate/EVALUATION_FINDINGS.md`'s held-out check) — no new filings,
no new document classes.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design below.*

- **Principle II (Empirical Parsing & Chunking Decisions)** — N/A to this feature directly (no
  parser or chunking-strategy change); the *retrieval* decision this feature makes is itself gated
  by Principle IX below, which plays the equivalent role for retrieval-mechanism choices.
- **Principle III (Idempotent, Auditable Pipeline)** — PASS. The new `chunk_type` label is computed
  deterministically from each chunk's existing source-block data; re-ingesting produces the same
  label every time, same as every other piece of chunk metadata today.
- **Principle IV (Separation of Concerns in Storage)** — PASS. The label lives alongside existing
  Pinecone vector metadata; no new storage location, nothing overwritten in place.
- **Principle VI (Human-in-the-Loop for Uncertain Extractions)** — PASS, N/A. `chunk_type` is a
  structural fact (did this chunk's source blocks include a table?), not a confidence estimate, so
  it does not introduce a new class of "uncertain extraction" needing `review_flag`. The spec's edge
  case for a mixed table+narrative chunk resolves deterministically (favors "table"), not via human
  review.
- **Principle IX (Fair, Pre-Registered Experiments)** — PASS, by design: this plan's whole purpose is
  satisfying this principle for a retrieval-mechanism change the way Principle II already requires it
  for parser/chunking/enrichment changes. One variable changes — the retrieval mode (existing
  fixed-similarity vs. new structural-label-boosted) — while embedding model (`llama-text-embed-v2`,
  unchanged), chunking strategy (`structure_aware`, unchanged), parser (`pdfplumber`, unchanged), and
  the underlying chunk text/embeddings (byte-for-byte identical per FR-002) are all held fixed. The
  scoring rubric (Hit Rate@3/source accuracy/evidence completeness, strict scoring) is the same
  rubric already used for every prior `mdna_extract` experiment, not invented for this one. The
  held-out set is used as the final check per this principle's own requirement, exactly as it already
  was for T033. Losing results are reported regardless of outcome (spec.md FR-007, SC-004).
- **Principle X (Spec-First Development)** — gate for *this plan itself*: no code in `src/folio/` or
  `tests/` is touched until `spec.md` and this `plan.md` are both reviewed and explicitly approved.

No violations requiring justification — Complexity Tracking is empty.

## Project Structure

### Documentation (this feature)

```text
specs/002-metadata-based-retrieval/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md         # Phase 1 output
├── quickstart.md        # Phase 1 output
└── tasks.md             # Phase 2 output (/speckit-tasks — not created by this plan)
```

No `contracts/` directory: this feature has no external API/UI surface (Pinecone metadata and a
Python-internal retrieval-mode parameter are not an external contract), consistent with the project
type being a single internal library/CLI, not a web service.

### Source Code (repository root)

```text
src/folio/
├── enrich.py        # add a tiny, standalone chunk_type computation (not gated by enrichment_enabled)
├── pipeline.py       # persist chunk_type into each record's Pinecone metadata at ingest time
├── store.py          # add the new named retrieval mode to PineconeStore.search()
└── evaluate.py        # (if evaluation logic lives here) run both modes, report both sets of numbers

tests/
├── test_enrich.py     # chunk_type computed correctly incl. the mixed table+narrative edge case
├── test_pipeline.py   # chunk_type metadata present on ingested records regardless of enrichment_enabled
├── test_store.py      # new retrieval mode: boost applies only within a documented score margin,
│                       # existing fixed-similarity mode is provably unchanged when not requested
└── test_evaluate.py   # (if present) evaluation harness can run and report both modes

experiments/04_evaluate/
└── EVALUATION_FINDINGS.md   # new numbered entry recording this experiment's real result
```

**Structure Decision**: Reuses the existing single-project layout (`src/folio/` + `tests/` +
`experiments/04_evaluate/`) exactly as `001-folio-evidence-pipeline` already established — no new
top-level directories, no new project type.

## Complexity Tracking

*No violations — table intentionally left empty.*

## Post-Design Constitution Re-check

Phase 0 (`research.md`) and Phase 1 (`data-model.md`, `quickstart.md`) design did not introduce
anything the initial Constitution Check above didn't already account for: no new storage location, no
new third-party dependency, no change to the embedded text or embedding model, and the retrieval-mode
comparison in `quickstart.md` Steps 2–3 explicitly holds every other variable fixed between the two
runs. Principle IX's gate still passes; no new violations to justify.
