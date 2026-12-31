# Tasks: Same-Document-Constrained Narrative Boosting for mdna_extract and us_sec_10k_filing

**Input**: Design documents from `/specs/003-narrative-boost-constrained/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, quickstart.md

**Tests**: Included — this project's existing test suite (`tests/test_store.py`) already covers
`narrative_boosted`'s current behavior from `002`, and this fix's own credibility depends on
provably reproducing, then fixing, the exact HELDOUT-009 cross-filing failure mode (FR-001).

**Organization**: Tasks are grouped by user story (US1: retry the fix for `mdna_extract`; US2:
extend to `us_sec_10k_filing`; US3: Research Operations reviews both promotion decisions
independently), per spec.md.

## Phase 1: Setup

No new setup — this feature reuses the existing `src/folio/` package, `tests/` suite, and
`experiments/04_evaluate/` directory structure exactly as `001-folio-evidence-pipeline` and
`002-metadata-based-retrieval` already established.

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: the same-filing constraint must exist and be unit-tested before any real experiment in
US1 or US2 can mean anything — both stories evaluate the same code change, just against different
classes' data.

- [ ] T001 In `src/folio/store.py`, replace the scalar boost-then-sort ranking in
  `PineconeStore.search()`'s `narrative_boosted` branch with the pairwise same-filing comparator
  from research.md Unknown 2 (`functools.cmp_to_key`): two candidates are compared using the
  existing `BOOST_MARGIN`-adjusted scores only when their `filename` metadata matches; candidates
  with different `filename` values are always compared on raw, unboosted `score` (FR-001). Reuse
  the existing `BOOST_MARGIN` and `CANDIDATE_MULTIPLIER` constants unchanged. Must not alter
  `mode="fixed"` in any way (FR-009).
- [ ] T002 [P] Tests in `tests/test_store.py`, added to the existing `narrative_boosted` test group:
  - A same-filename case (HELDOUT-004-shaped): a narrative candidate within `BOOST_MARGIN` of a
    higher-scoring table candidate **from the same filename** is still promoted ahead of it —
    confirms today's `002` boost behavior is unchanged for the case it already got right.
  - A cross-filename regression case (HELDOUT-009-shaped): a narrative candidate within
    `BOOST_MARGIN` of a higher-scoring table candidate **from a different filename** is **not**
    promoted — the table candidate keeps its original rank, exactly as if boosting were off for
    that comparison (spec.md Edge Cases).
  - `mode="fixed"` produces byte-for-byte identical results to before this change, on the same
    fixture candidate set.
  - The three existing `narrative_boosted` tests from `002`
    (`test_narrative_boosted_promotes_a_close_scoring_narrative_candidate`,
    `test_narrative_boosted_does_not_displace_a_clearly_winning_table_candidate`,
    `test_narrative_boosted_fetches_a_wider_pool_and_returns_exactly_top_k`) still pass unchanged —
    their fixtures use a single filename throughout, so the new constraint does not change their
    outcome.

**Checkpoint**: the same-filing-constrained `narrative_boosted` mode is implemented and unit-tested
— ready to run real experiments against both classes' production data.

---

## Phase 3: User Story 1 - Retry the fix for mdna_extract (Priority: P1) 🎯 MVP

**Goal**: Real, comparable Hit Rate@3 / source accuracy / evidence completeness numbers for
`mdna_extract` under the current baseline and the constrained boost, with HELDOUT-009 and
HELDOUT-004 checked directly.

**Independent Test**: Run `folio evaluate` and `folio evaluate --held-out --class mdna_extract`
against both modes and inspect the reported metrics and the two named questions' per-question
results — no write-up needs to exist yet for this story to be complete and verifiable on its own.

### Implementation for User Story 1

- [ ] T003 [US1] Run `folio evaluate --class mdna_extract` and
  `folio evaluate --held-out --class mdna_extract` (mode `fixed`, quickstart.md Step 1) and confirm
  the numbers match the already-recorded 66.7%/50.0% golden and 55.0% held-out baseline exactly — a
  mismatch means some other variable moved and the comparison is not valid per Constitution
  Principle IX.
- [ ] T004 [US1] Run the same two commands with `--retrieval-mode narrative_boosted`
  (quickstart.md Step 2, now the same-filing-constrained version from T001) and record the four
  resulting numbers.
- [ ] T005 [US1] From T004's per-question output, directly confirm: HELDOUT-009 is a hit again
  (the constraint stopped the CSG Systems cross-filing promotion that broke it under `002`'s
  unconstrained boost), and HELDOUT-004 is still a hit (the same-filing case the constraint must
  not break) — spec.md SC-002, quickstart.md Step 3.
- [ ] T006 [US1] Using the existing per-question JSON output and the question IDs
  `EVALUATION_FINDINGS.md` already names as `mdna_extract`'s narrative-vs-table misses (the 4 golden
  misses + 9 held-out misses from `002`'s own write-up), compute Hit Rate@3 restricted to that
  subset for both T003 and T004's results (spec.md SC-003, quickstart.md Step 4).

**Checkpoint**: `mdna_extract`'s real before/after numbers exist, with HELDOUT-009 specifically
confirmed fixed and HELDOUT-004 confirmed not broken — User Story 1 is complete and independently
verifiable.

---

## Phase 4: User Story 2 - Extend the fix to us_sec_10k_filing (Priority: P2)

**Goal**: The same real test as US1, for the class with the larger (32.4-point) gap.

**Independent Test**: Run `folio evaluate` and `folio evaluate --held-out --class us_sec_10k_filing`
against both modes and inspect the reported metrics and the two spot-checked questions' per-question
results — independent of whether US1 is complete or what US1 found.

### Implementation for User Story 2

- [ ] T007 [US2] Read-only verification against the live `us_sec_10k_filing_v1` namespace: confirm
  `chunk_type` metadata is present and split between `"table"` and `"narrative"` across a broad
  sample of its 2,472 records (research.md Unknown 1 already confirmed this on an initial sample;
  this task widens the check before relying on it for a real experiment). Per Constitution
  Principle III, no re-ingestion is performed — re-running `folio ingest` against unchanged source
  PDFs under an unchanged manifest version would be a no-op and would not change this verification's
  result (FR-002/FR-003/FR-004's intent is already satisfied by the current production state).
- [ ] T008 [US2] Run `folio evaluate --class us_sec_10k_filing` and
  `folio evaluate --held-out --class us_sec_10k_filing` (mode `fixed`, quickstart.md Step 1) and
  confirm the numbers match the already-recorded 63.6% golden and 31.2% held-out baseline exactly.
- [ ] T009 [US2] Run the same two commands with `--retrieval-mode narrative_boosted`
  (quickstart.md Step 2) and record the four resulting numbers.
- [ ] T010 [US2] From T009's per-question output, directly confirm whether HELDOUT-US-001 (the
  $42.4M cash-equivalents footnote, ARCA p.59) and HELDOUT-US-013 (the $3.07M/$2.61M FFO
  reconciliation, Wheeler p.30) — the two questions already spot-checked in the original held-out
  finding as losing to a generic headline table — are now hits (spec.md User Story 2 Acceptance
  Scenario 2, quickstart.md Step 3).
- [ ] T011 [US2] Using the existing per-question JSON output and `us_sec_10k_filing`'s own
  narrative-vs-table miss subset (the `search_wrong_page` misses `EVALUATION_FINDINGS.md`'s held-out
  section already identifies, 11 of 16), compute Hit Rate@3 restricted to that subset for both T008
  and T009's results (spec.md SC-003, quickstart.md Step 4).

**Checkpoint**: `us_sec_10k_filing`'s real before/after numbers exist, with its two spot-checked
questions specifically re-examined — User Story 2 is complete and independently verifiable,
regardless of US1's outcome.

---

## Phase 5: User Story 3 - Research Operations reviews each class's promotion decision independently (Priority: P3)

**Goal**: A single, reviewable written record stating both classes' real results and two separate,
independently reasoned promote/don't-promote recommendations.

**Independent Test**: Read the findings entry alone (no code execution) and confirm it states real
numbers for both classes on both evaluation sets, plus two separate recommendations, each reasoned
on its own class's numbers only.

### Implementation for User Story 3

- [ ] T012 [US3] Add a new numbered entry to `experiments/04_evaluate/EVALUATION_FINDINGS.md` (same
  format as `002`'s own entry) covering `mdna_extract`: the methodology (the same-filing comparator
  change, one variable per Constitution Principle IX), T003/T004's full-set numbers, T006's
  miss-subset numbers, T005's direct HELDOUT-009/HELDOUT-004 confirmation, whether spec.md SC-003 and
  SC-004 both held for this class, and a plain promote/don't-promote recommendation with reasoning.
- [ ] T013 [US3] In the same entry, add `us_sec_10k_filing`'s own section: T008/T009's full-set
  numbers, T011's miss-subset numbers, T010's direct HELDOUT-US-001/HELDOUT-US-013 confirmation,
  whether SC-003 and SC-004 both held for this class, and a separate promote/don't-promote
  recommendation — explicitly stated as independent of `mdna_extract`'s recommendation in T012
  (spec.md User Story 3 Acceptance Scenario 2; a negative result for one class must not qualify or
  suppress a positive result for the other).
- [ ] T014 [US3] If and only if `mdna_extract`'s SC-003 and SC-004 both held (T012): update
  `config/manifest.json`'s `mdna_extract` entry to record the same-filing-constrained
  `narrative_boosted` mode as its approved default, citing T012's write-up as the
  `justifying_experiment` (Constitution Principle VIII). If either did not hold, skip this task
  entirely — `mode="fixed"` remains `mdna_extract`'s production default, unchanged.
- [ ] T015 [US3] If and only if `us_sec_10k_filing`'s SC-003 and SC-004 both held (T013): update
  `config/manifest.json`'s `us_sec_10k_filing` entry the same way, citing T013's write-up. This
  decision is made independently of T014 — one class may be promoted while the other is not
  (spec.md Edge Cases).
- [ ] T016 [US3] Update `README.md`'s status/results sections to reflect whichever of T014/T015
  actually ran, and to note the held, honest result for whichever class did not get promoted — same
  transparency standard as the project's existing treatment of `002`'s own non-promotion.

**Checkpoint**: Both classes' outcomes — whichever way each goes — are fully documented, and any
warranted promotion has happened; an unwarranted one has not, for either class independently.

---

## Final Phase: Polish & Cross-Cutting Concerns

- [ ] T017 [P] Run the full test suite (`python -m pytest tests/ -q`) and `ruff check .`; fix any
  failures.
- [ ] T018 Update `README.md`'s test count if the total changed (same self-consistency discipline as
  this project's prior idempotency-fix commit).
- [ ] T019 Walk through `quickstart.md` end to end once more as a final sanity check before
  considering the feature done.

---

## Dependencies & Execution Order

- **Phase 2 (Foundational)** blocks both US1 and US2 — the same-filing-constrained mode must exist
  and be unit-tested before any evaluation run against it means anything, for either class.
- **User Story 1 (P1)** and **User Story 2 (P2)** have no dependency on each other and are each
  independently testable/verifiable — `mdna_extract`'s numbers (T003–T006) and `us_sec_10k_filing`'s
  numbers (T007–T011) can be produced in either order, or in parallel, once Phase 2 is done.
- **User Story 3 (P3)** depends on both US1's output (T003–T006) and US2's output (T007–T011) — it
  cannot write a complete, two-class findings entry before both classes' real numbers exist. This is
  sequential by nature (each class's decision needs its own evidence first), not a chosen
  dependency — but T012 (mdna_extract's section) only needs US1's output and could be drafted before
  US2 finishes, if desired.
- **Final Phase** depends on US3 being complete (whatever manifest changes T014/T015 made, if any,
  need to exist before a full-suite run confirms nothing broke).

### Parallel Opportunities

- T002 (foundational tests) proceeds after T001 (same file dependency, not parallel with it, but
  can be written test-first per the project's existing pattern — write failing tests, then T001
  makes them pass).
- Once Phase 2 (T001–T002) is done, **User Story 1 (T003–T006) and User Story 2 (T007–T011) can run
  entirely in parallel** — they touch different Pinecone namespaces, different evaluation CLI
  invocations, and different question sets, with no shared files or state.
- T014 and T015 (the two manifest updates) are independent of each other and, if both are warranted,
  can be done in either order or in parallel — each touches the same file (`config/manifest.json`)
  but a different top-level key, so care is needed only to avoid a literal merge conflict if done by
  different people at the same time, not a logical one.

## Implementation Strategy

**MVP = User Story 1.** Phase 2 (Foundational) + Phase 3 (US1) alone already deliver this feature's
core, most time-sensitive value: proof (or disproof) that the HELDOUT-009 cross-filing bug is fixed
for `mdna_extract` without re-breaking HELDOUT-004. Phase 4 (US2) extends the same proof to the class
with the larger gap, and Phase 5 (US3) turns both into reviewable, independent decisions — valuable,
but the core experiment is complete and inspectable the moment US1's checkpoint is reached.
