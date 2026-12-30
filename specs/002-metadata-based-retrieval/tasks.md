# Tasks: Metadata-Based Retrieval Boosting for mdna_extract

**Input**: Design documents from `/specs/002-metadata-based-retrieval/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, quickstart.md

**Tests**: Included — this project's existing test suite (`tests/`) covers every module touched here,
and the fix's own credibility depends on provably not altering embedded text (FR-002).

**Organization**: Tasks are grouped by user story (US1: run the pre-registered experiment; US2:
Research Operations reviews the promotion decision), per spec.md.

## Phase 1: Setup

No new setup — this feature reuses the existing `src/folio/` package, `tests/` suite, and
`experiments/04_evaluate/` directory structure exactly as `001-folio-evidence-pipeline` established.

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: the `chunk_type` label and the new retrieval mode must both exist before the experiment
in US1 can run.

- [ ] T001 Add a standalone `chunk_type(chunk, blocks_by_id) -> Literal["table", "narrative"]`
  function to `src/folio/enrich.py`, reusing the existing `has_table` detection logic already in
  `enrich_chunk` (data-model.md: `Entity: Chunk structural label`) but callable independent of
  `enrichment_enabled` (research.md Unknown 3). Must not read or modify `chunk.original_text`.
- [ ] T002 [P] Unit tests for T001 in `tests/test_enrich.py`: a chunk with a table-sourced block →
  `"table"`; a chunk with none → `"narrative"`; a chunk with both a table-sourced and a non-table-
  sourced block → `"table"` (data-model.md's documented tie-break); confirm the function never
  touches `chunk.original_text`.
- [ ] T003 In `src/folio/pipeline.py`, call the new `chunk_type` function unconditionally (not
  gated by `entry.enrichment_enabled`) when building each record's Pinecone metadata, adding a
  `chunk_type` key alongside the existing metadata fields.
- [ ] T004 [P] Test in `tests/test_pipeline.py`: ingest the fixture PDF with `enrichment_enabled`
  both on and off, and in both cases assert every upserted record's metadata includes a
  `chunk_type` of `"table"` or `"narrative"`, and that `original_text`/the embedded input text is
  identical between the two runs (FR-002).
- [ ] T005 Add `BOOST_MARGIN = 0.05` and `CANDIDATE_MULTIPLIER = 4` module-level constants to
  `src/folio/store.py` (research.md Unknowns 1–2).
- [ ] T006 Add a `mode: Literal["fixed", "narrative_boosted"] = "fixed"` parameter to
  `PineconeStore.search()` in `src/folio/store.py` (data-model.md: `Entity: Retrieval mode`). When
  `"fixed"`, behavior is byte-for-byte identical to today (FR-004) — no behavior change for any
  existing caller that doesn't pass `mode`. When `"narrative_boosted"`, query for
  `top_k * CANDIDATE_MULTIPLIER` candidates, then apply the documented score adjustment: a
  `chunk_type="narrative"` candidate is moved above a `chunk_type="table"` candidate whose raw score
  is within `BOOST_MARGIN` of it, then return the top `top_k` by adjusted order.
- [ ] T007 [P] Tests in `tests/test_store.py`: (a) `mode="fixed"` (and the default, no `mode` passed)
  produce identical results to the current implementation on a fixture candidate set; (b)
  `mode="narrative_boosted"` promotes a narrative candidate scoring within `BOOST_MARGIN` of a
  higher-scoring table candidate, ahead of it; (c) a table candidate beating every narrative
  candidate by more than `BOOST_MARGIN` is *not* displaced; (d) exactly `top_k` results are
  returned in both modes.

**Checkpoint**: `chunk_type` metadata exists on ingest, and both retrieval modes are implemented and
unit-tested — ready to run the real experiment.

---

## Phase 3: User Story 1 - Run the pre-registered experiment (Priority: P1) 🎯 MVP

**Goal**: Produce real, comparable Hit Rate@3 / source accuracy / evidence completeness numbers for
both retrieval modes, on both the golden and held-out sets, against the real production index.

**Independent Test**: Run `folio evaluate` and `folio evaluate --held-out` against both modes and
inspect the reported metrics — no write-up or promotion decision needs to exist yet for this story
to be complete and verifiable on its own.

### Implementation for User Story 1

- [ ] T008 [US1] Add a `--retrieval-mode` option (`Literal["fixed", "narrative_boosted"]`, default
  `"fixed"`) to the `evaluate` command in `src/folio/cli.py`, threaded through to
  `run_experiment()`.
- [ ] T009 [US1] Add a `retrieval_mode` parameter to `run_experiment()` in `src/folio/evaluate.py`,
  passed through to its internal `store.search(...)` call (quickstart.md Steps 2–3).
- [ ] T010 [P] [US1] Test in `tests/test_evaluate.py`: `run_experiment` with each retrieval mode
  calls `store.search(...)` with the matching `mode` argument (using the existing `FakeStore`-style
  fixture), and the default (no `retrieval_mode` passed) matches today's call exactly.
- [ ] T011 [US1] Re-ingest the five `mdna_extract` filings already used for T033's held-out check
  (quickstart.md Step 1), confirming via a direct Pinecone fetch on a few known record IDs that
  `original_text` and embedding vectors are unchanged from before this feature (FR-002) — this is a
  manual verification step, not new code; record the confirmation in the experiment write-up (T015).
- [ ] T012 [US1] Run `folio evaluate --class mdna_extract` and
  `folio evaluate --held-out --class mdna_extract` (mode `fixed`, quickstart.md Step 2) and confirm
  the numbers match the already-recorded 66.7%/50.0% golden and 55.0% held-out baseline exactly — a
  mismatch means some other variable moved and the comparison is not valid per Principle IX.
- [ ] T013 [US1] Run the same two commands with `--retrieval-mode narrative_boosted`
  (quickstart.md Step 3) and record the four resulting numbers.
- [ ] T014 [US1] Using the existing per-question JSON output and the question IDs
  `EVALUATION_FINDINGS.md` already names as narrative-vs-table misses (FOLIO-004, FOLIO-007,
  FOLIO-008, FOLIO-014, and the 9 held-out misses), compute Hit Rate@3 restricted to that subset for
  both T012 and T013's results (quickstart.md Step 4).

**Checkpoint**: Real before/after numbers exist for both evaluation sets and the miss subset — User
Story 1 is complete and independently verifiable.

---

## Phase 4: User Story 2 - Research Operations reviews the promotion decision (Priority: P2)

**Goal**: A reviewable, honest written record of the experiment's result and a clear recommendation.

**Independent Test**: Read the findings entry alone (no code execution) and confirm it states real
numbers for both evaluation sets and a plain promote/don't-promote recommendation with reasoning.

### Implementation for User Story 2

- [ ] T015 [US2] Add a new numbered entry to `experiments/04_evaluate/EVALUATION_FINDINGS.md`
  (same format as the existing seven runs), stating: the methodology (one variable changed, per the
  Constitution Check in plan.md); the full-set numbers from T012/T013; the miss-subset numbers from
  T014; whether SC-002 held (subset improved) and whether SC-003 held (neither full set regressed);
  and a plain promote/don't-promote recommendation. A negative result is written up with the same
  honesty as the project's existing ~55% estimate (spec.md Assumptions) — not reframed as a win.
- [ ] T016 [US2] If and only if SC-002 and SC-003 both hold: update `config/manifest.json`'s
  `mdna_extract` entry to record the new retrieval mode as its approved default (citing T015's
  write-up as the `justifying_experiment`, per Constitution Principle VIII), and update
  README.md's Results section to reflect the new numbers. If either does not hold, skip this task
  entirely — the current `fixed` mode and today's numbers remain production, unchanged, and T015's
  honest negative write-up is the complete deliverable.

**Checkpoint**: The experiment's outcome — whichever way it goes — is fully documented and, if
warranted, promoted; if not warranted, left alone with no production change.

---

## Final Phase: Polish & Cross-Cutting Concerns

- [ ] T017 [P] Run the full test suite (`python -m pytest tests/ -q`) and `ruff check .`; fix any
  failures.
- [ ] T018 Update README.md's test count if the total changed (same self-consistency discipline as
  this project's prior idempotency-fix commit).
- [ ] T019 Walk through `quickstart.md` end to end once more as a final sanity check before
  considering the feature done.

---

## Dependencies & Execution Order

- **Phase 2 (Foundational)** blocks both user stories — `chunk_type` metadata and the new retrieval
  mode must exist before any evaluation run means anything.
- **User Story 1 (P1)** has no dependency on User Story 2 and is independently testable/verifiable
  on its own (its numbers are real whether or not anyone writes them up).
- **User Story 2 (P2)** depends on User Story 1's output (T012–T014's numbers) — it cannot start
  meaningfully before US1's checkpoint, unlike the usual "stories are parallel" pattern; this is
  sequential by nature (a decision needs its evidence first), not a chosen dependency.
- **Final Phase** depends on both stories being complete.

### Parallel Opportunities

- T002, T004, T007, T010 (test-writing tasks) can each proceed in parallel with their sibling
  implementation task's review, though each depends on its own implementation task (T001, T003,
  T006, T009 respectively) being written first to know the exact function signature to test against.
- T011 (re-ingest) and T005/T006 (store.py changes) touch different files and can proceed in
  parallel once T001/T003 (the metadata side) are done.

## Implementation Strategy

**MVP = User Story 1.** Phase 2 (Foundational) + Phase 3 (US1) alone already deliver the entire
point of this feature: real numbers proving or disproving the fix. Phase 4 (US2) is the write-up and
optional promotion — valuable, but the experiment itself is complete and inspectable the moment US1's
checkpoint is reached.
