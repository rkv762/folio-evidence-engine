# Feature Specification: Metadata-Based Retrieval Boosting for mdna_extract

**Feature Branch**: `002-metadata-based-retrieval`

**Created**: 2026-12-30

**Status**: Draft — awaiting review and "go ahead" per the Spec-First workflow (Constitution Principle X)

**Input**: User description: "Metadata-based retrieval boosting for mdna_extract (narrative-vs-table
competition fix) — wire a `chunk_type` (table/narrative) metadata signal into retrieval, as a
pre-registered experiment against the golden and held-out evaluation sets, to address the
narrative-vs-table miss pattern documented in EVALUATION_FINDINGS.md."

## Background

`mdna_extract`'s held-out evaluation (T033, FR-022) is stable at ~55% Hit Rate@3, against 66.7% on
the golden set that justified its approval. `experiments/04_evaluate/EVALUATION_FINDINGS.md`
documents that **every one of the 9 held-out misses, and several golden-set misses, is the same
failure mode**: an MD&A narrative sentence that states the specific figure a question asks about
loses retrieval to a financial-statement table from the same filing that shares scoring vocabulary
(units, years, currency symbols) with the question, even though the table itself doesn't contain
the answer.

Seven prior experiments (chunk size, prepending enrichment-header context into the embedded text,
swapping parsers) are documented as having been tried already, and none fixed this — several made
it worse, specifically because they changed *what text gets embedded*, diluting each chunk's
distinguishing vocabulary rather than sharpening it. `EVALUATION_FINDINGS.md`'s own findings name an
untried direction: "retrieval-time help (keyword/metadata filtering ... not yet wired into
`store.search()`)" — a mechanism that acts *after* similarity search, on structural metadata, rather
than changing the embedded text at all.

This feature specifies that untried mechanism, as its own pre-registered experiment (Constitution
Principle IX), scoped narrowly to `mdna_extract` only.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Run the pre-registered experiment (Priority: P1)

As a member of Forward Deployed Engineering, I re-ingest the same five `mdna_extract` filings with
a structural "is this a table or narrative text" signal attached to each piece of evidence, then run
the project's existing evaluation commands against both the current retrieval behavior and a new
retrieval behavior that uses that signal, so that the comparison is real, reproducible, and run
against the same production index used for every prior evaluation in this project.

**Why this priority**: Without a real, pre-registered before/after comparison on both the golden and
held-out sets, no change to `mdna_extract`'s retrieval behavior can be promoted under Constitution
Principle IX — this is the entire deliverable of the feature.

**Independent Test**: Can be fully tested by running `folio evaluate` and `folio evaluate --held-out`
against both configurations and inspecting the reported metrics — no UI or other feature depends on
this story being done first.

**Acceptance Scenarios**:

1. **Given** the five `mdna_extract` filings already ingested for evaluation, **When** they are
   re-ingested with the new structural signal attached, **Then** every chunk's underlying extracted
   text and its embedding vector are byte-for-byte identical to the current baseline — only the
   structural signal is new, so the comparison isolates one variable.
2. **Given** both configurations are indexed, **When** the golden (30Q) and held-out (20Q) evaluation
   commands are run against each, **Then** Hit Rate@3, source accuracy, and evidence completeness are
   reported for both, overall and specifically on the subset of questions already tagged as
   narrative-vs-table misses.

---

### User Story 2 - Research Operations reviews the promotion decision (Priority: P2)

As a Research Operations reviewer, I can read a single findings write-up that states the before/after
numbers for both evaluation sets, whether the new retrieval behavior is being proposed as the new
`mdna_extract` default, and the honest reasoning either way — consistent with how every other
retrieval decision in this project has been documented (`EVALUATION_FINDINGS.md`,
`reports/5_decision_memo.md`).

**Why this priority**: The experiment in User Story 1 is worthless to the project if its result isn't
turned into a clear, reviewable decision — this project's own constitution requires that every
approved configuration trace to a real experiment write-up, not just a code change.

**Independent Test**: Can be tested by reading the findings write-up alone (no code execution needed)
and confirming it states real numbers, not estimates, for both evaluation sets, and a clear
promote/don't-promote recommendation with reasoning.

**Acceptance Scenarios**:

1. **Given** the experiment in User Story 1 has run, **When** the findings are written up, **Then**
   the write-up states Hit Rate@3/source accuracy/evidence completeness for both configurations on
   both evaluation sets, not just the subset of previously-missed questions.
2. **Given** the new retrieval behavior does not improve one of the two evaluation sets (even if it
   improves the other, or the previously-missed subset), **When** the findings are written up,
   **Then** the write-up recommends against promoting it to the new default, and says so plainly.

---

### Edge Cases

- What happens when a chunk's source block is ambiguous (partially table, partially narrative —
  e.g. a table with a narrative caption in the same chunk)? The structural signal must resolve to
  exactly one of "table" or "narrative" per chunk (ties favor "table", since the existing
  `has_table` detection already treats any table-sourced block as making a chunk a table chunk) —
  no third value, no per-chunk fractional weighting.
- What happens when a query asks a question with no numeric figure, or is itself ambiguous as to
  whether it wants a table value or narrative context? The boost must not special-case the query;
  it only ever changes how candidate chunks already returned by similarity search are scored
  relative to each other, so a query that would currently return all-narrative or all-table results
  is unaffected either way.
- What happens if the boosted configuration makes the golden set worse while improving the held-out
  set, or vice versa? Per Success Criteria below, this counts as "do not promote" — both sets must
  improve (or at minimum, neither may regress) for promotion to be recommended.
- What happens to document classes other than `mdna_extract`? Out of scope — no other class's
  manifest entry, ingested data, or evaluation results are touched by this feature.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST compute, for every chunk produced during `mdna_extract` ingestion, a
  structural label with exactly two possible values — "table" or "narrative" — based on whether the
  chunk's source parsed blocks include a table block, independent of whether full enrichment
  (`manifest.json`'s `enrichment_enabled`) is on or off for the class.
- **FR-002**: The system MUST persist this label as metadata alongside each chunk's vector in
  Pinecone, without altering the chunk's `original_text` or the text that gets embedded in any way —
  the embedding computed for a chunk MUST be identical whether or not this feature is enabled.
- **FR-003**: The system MUST provide a retrieval mode that, given this label, is capable of favoring
  "narrative" chunks over "table" chunks when their similarity scores are close, as a documented,
  deterministic, explainable adjustment — not a black-box reranker and not a call to an external
  model or service.
- **FR-004**: The existing fixed-similarity-search path (the one FR-017 in `001-folio-evidence-pipeline`
  governs, used for every already-concluded chunking/enrichment comparison) MUST remain available
  and unchanged — the new retrieval mode is additive and explicitly selected, not a silent
  replacement.
- **FR-005**: The system MUST re-ingest the same five `mdna_extract` filings already used for the
  held-out evaluation check (T033), producing data compatible with both the existing and the new
  retrieval mode, into the project's real production Pinecone index (same evaluation methodology as
  every prior experiment in this project — no mocked or local-only evaluation run).
- **FR-006**: The system MUST run the existing `folio evaluate` (golden, 30 questions) and
  `folio evaluate --held-out` (20 questions) commands, unmodified, against both the current and the
  new retrieval mode, and report Hit Rate@3, source accuracy, and evidence completeness for each —
  both overall and restricted to the subset of questions `EVALUATION_FINDINGS.md` already
  identifies as narrative-vs-table misses.
- **FR-007**: The system MUST record the experiment's full findings — methodology, before/after
  numbers for both evaluation sets, and a promote/don't-promote recommendation with reasoning — in a
  written artifact consistent with this project's existing experiment-documentation pattern
  (`EVALUATION_FINDINGS.md`'s own numbered-run format).
- **FR-008**: Promoting the new retrieval mode as `mdna_extract`'s new default MUST require that it
  does not regress Hit Rate@3 on either the golden set or the held-out set relative to the current
  baseline, per Constitution Principle IX's pre-registered-experiment requirement — a result that
  helps one set while regressing the other MUST be reported as "do not promote," not left to
  implicit judgment.

### Key Entities *(include if feature involves data)*

- **Chunk structural label**: A new, minimal piece of metadata per chunk — "table" or "narrative" —
  stored alongside the existing Pinecone vector metadata (`document_id`, `page_start`, `page_end`,
  etc.), computed once at ingestion time from already-available structural information (which parsed
  blocks a chunk came from), not from the chunk's text content.
- **Retrieval mode**: A named, selectable search behavior — the existing fixed-similarity search, or
  the new structural-label-aware search — so a caller (the evaluation harness, the pipeline, the
  hosted UI) can explicitly choose which one to use, never an implicit global toggle.
- **Experiment findings artifact**: A written record of this feature's single pre-registered
  experiment, following the same format as every prior entry in `EVALUATION_FINDINGS.md`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The experiment reports real Hit Rate@3, source accuracy, and evidence completeness for
  both the current and the new retrieval mode, on both the 30-question golden set and the 20-question
  held-out set — four complete sets of numbers, none estimated or simulated.
- **SC-002**: On the subset of questions `EVALUATION_FINDINGS.md` already identifies as
  narrative-vs-table misses, the new retrieval mode's Hit Rate@3 is measurably higher than the
  current baseline's — the specific failure mode this feature targets is shown to actually improve,
  not just theorized to.
- **SC-003**: The new retrieval mode's Hit Rate@3 on the full golden set and the full held-out set is
  not lower than the current baseline's on either set — the fix does not trade a win on previously-
  missed questions for a new loss on previously-correct ones.
- **SC-004**: A written recommendation (promote or don't-promote, with reasoning) exists and is
  reviewable independent of re-running any code — a future reader can understand the decision from
  the write-up alone, as with every prior entry in `EVALUATION_FINDINGS.md`.

## Assumptions

- The five filings, golden question set, and held-out question set already used for `mdna_extract`'s
  existing evaluation (T033, the 30-question golden set, the 20-question held-out set) are reused
  unchanged — no new filings or questions are introduced by this feature.
- "Close" similarity scores, for the purpose of FR-003's score adjustment, is a `plan.md`-level
  implementation decision (e.g. a fixed score margin or a fixed candidate-pool width), not specified
  here — this spec only requires that the adjustment be deterministic and documented, not a specific
  formula.
- This feature does not reopen or invalidate FR-017 in `001-folio-evidence-pipeline`, which governed
  only the now-concluded chunking/enrichment comparison experiments — the new retrieval mode is
  additive, not a replacement of that already-approved, already-used fixed-search path.
- If the new retrieval mode is not promoted (SC-003 isn't met), the feature's `pages_by_document`-style
  real-and-honest reporting still counts as complete delivery — a negative result, reported honestly,
  is this project's existing standard (see `reports/5_decision_memo.md`'s treatment of ~55% as the
  honest current estimate), not a failure of this feature.
- No change is made to any document class other than `mdna_extract`, to the hosted web UI, or to any
  already-ingested data for other classes.
