# Feature Specification: Same-Document-Constrained Narrative Boosting for mdna_extract and us_sec_10k_filing

**Feature Branch**: `003-narrative-boost-constrained`

**Created**: 2026-12-31

**Status**: Draft — awaiting review and "go ahead" per the Spec-First workflow (Constitution Principle X)

**Input**: User description: "Same-document-constrained narrative boosting for mdna_extract and
us_sec_10k_filing (fixing 002-metadata-based-retrieval's known flaw) — restrict a promoted narrative
candidate to come from the same filing as the table candidate it would displace, and extend the
underlying `chunk_type` metadata signal to `us_sec_10k_filing`, as a pre-registered experiment
against both classes' golden and held-out evaluation sets."

## Background

`002-metadata-based-retrieval` built and evaluated a `chunk_type` ("table"/"narrative") metadata
field plus an opt-in `PineconeStore.search(mode="narrative_boosted")` for `mdna_extract`, which
widens the candidate pool and promotes a narrative candidate over a competing table candidate when
their similarity scores are within a fixed margin. It was evaluated honestly and **not promoted**:
the net effect on the full held-out set was one win (HELDOUT-004) traded for one new loss
(HELDOUT-009) — the aggregate number looked unchanged, but the miss set underneath it did not.

Direct inspection showed exactly why: HELDOUT-009's correct answer was BCB Bancorp's own table
chunk, but a narrative chunk from CSG Systems's filing — a completely different company — scored
close enough to get promoted ahead of it. The boost rule could tell that a candidate was
"narrative" and that its score was close to a competing "table" candidate's, but had no way to tell
whether that narrative candidate was even about the same filing, let alone relevant to the
question's actual subject. `EVALUATION_FINDINGS.md` names the direct fix for exactly this failure
mode as a future attempt, explicitly out of `002`'s scope: restricting a promoted narrative
candidate to come from the same filing as the table candidate it would displace.

Separately, `us_sec_10k_filing`'s own first evaluation cycle (approved 2026-12-30) found a much
larger version of the identical underlying problem: a 32.4-point golden-vs-held-out gap (63.6% to
31.2%), confirmed via `folio search` spot-checks to be the same failure mode — a generic headline
financial-statement table outranking a specific footnote/narrative detail — made worse by a full
10-K having many more competing generic tables than `mdna_extract`'s pre-extracted MD&A sections.
`us_sec_10k_filing` has no `chunk_type` metadata at all today: that computation was only ever wired
up for `mdna_extract`'s ingestion path, and the class has `enrichment_enabled: false`.

This feature specifies the same-filing constraint as a narrowing of the existing `narrative_boosted`
mode (not a new, third mode), extends `chunk_type` computation to `us_sec_10k_filing`, and
pre-registers one experiment (Constitution Principle IX) covering both classes, each evaluated and
promoted or not independently of the other.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Retry the fix for mdna_extract with the same-filing constraint (Priority: P1)

As a member of Forward Deployed Engineering, I add a same-filing constraint to the existing
`narrative_boosted` search mode and re-run the project's existing evaluation commands for
`mdna_extract` against both the current baseline and the constrained boost, so that the exact
failure mode that sank `002`'s attempt (a narrative candidate from an unrelated filing displacing
the correct answer) is directly tested and either shown fixed or shown not fixed, honestly.

**Why this priority**: `mdna_extract` already has `chunk_type` metadata and a working (if
not-promoted) boost mode from `002` — this is the smallest, fastest increment that directly tests
`EVALUATION_FINDINGS.md`'s own named next step, and delivers a real promote/don't-promote answer
for one class even if `us_sec_10k_filing` work in User Story 2 is not yet done.

**Independent Test**: Can be fully tested by running `folio evaluate` and `folio evaluate --held-out`
for `mdna_extract` against the current baseline and the same-filing-constrained boost, and confirming
HELDOUT-009 no longer regresses while HELDOUT-004 (or an equivalent previously-missed question)
still improves.

**Acceptance Scenarios**:

1. **Given** the same-filing constraint is added to `narrative_boosted`, **When** `mdna_extract`'s
   HELDOUT-009 is retrieved under the constrained mode, **Then** the CSG Systems narrative chunk
   from a different filing is not eligible to be promoted ahead of BCB Bancorp's own correct table
   chunk, because it is not from the same filing.
2. **Given** the five `mdna_extract` filings already ingested with `chunk_type` metadata from `002`,
   **When** the golden (30Q) and held-out (20Q) evaluation commands are run against both the current
   baseline and the constrained boost, **Then** Hit Rate@3, source accuracy, and evidence
   completeness are reported for both, overall and on the subset of questions already tagged as
   narrative-vs-table misses.

---

### User Story 2 - Extend the fix to us_sec_10k_filing (Priority: P2)

As a member of Forward Deployed Engineering, I extend `chunk_type` metadata computation to
`us_sec_10k_filing`'s ingestion path, independent of that class's `enrichment_enabled` setting, and
re-ingest its four filings so the same-filing-constrained boost mode can be evaluated for this class
too, so that the class with the larger, more severe gap gets the same real test as `mdna_extract`.

**Why this priority**: `us_sec_10k_filing`'s 32.4-point gap is worse than `mdna_extract`'s, but the
class currently has no `chunk_type` metadata at all — this story is the prerequisite infrastructure
before any evaluation of the boost can happen for this class, and is sequenced after User Story 1
because it reuses the same constrained-boost mechanism that story proves out first.

**Independent Test**: Can be fully tested by re-ingesting `us_sec_10k_filing`'s four filings,
confirming via `folio trace` that `original_text` and embeddings are byte-for-byte unchanged from
the current production index, and confirming `chunk_type` metadata is now present and correctly
split between "table" and "narrative" per chunk.

**Acceptance Scenarios**:

1. **Given** `us_sec_10k_filing`'s manifest entry has `enrichment_enabled: false`, **When** the four
   filings are re-ingested, **Then** `chunk_type` metadata is computed and persisted for every chunk
   regardless of that setting, and every chunk's `original_text` and embedding vector are
   byte-for-byte identical to the current baseline.
2. **Given** `chunk_type` metadata now exists for `us_sec_10k_filing`, **When** the golden (11Q) and
   held-out (16Q) evaluation commands are run against both the current baseline and the
   same-filing-constrained boost, **Then** Hit Rate@3, source accuracy, and evidence completeness
   are reported for both, overall and on the subset of questions already identified as
   narrative-vs-table misses (including HELDOUT-US-001 and HELDOUT-US-013).

---

### User Story 3 - Research Operations reviews each class's promotion decision independently (Priority: P3)

As a Research Operations reviewer, I can read a single findings write-up that states the
before/after numbers for both classes on both evaluation sets, and a separate promote/don't-promote
recommendation with reasoning for each class, so that `mdna_extract` can be promoted even if
`us_sec_10k_filing` is not (or vice versa) — the two classes' manifests are never forced to move
together.

**Why this priority**: The experiments in User Stories 1 and 2 are worthless to the project if their
results aren't turned into clear, independently reviewable decisions — this project's constitution
requires every approved configuration to trace to a real experiment write-up, and `002` already
established that a flat aggregate number can hide a regression, so each class's reasoning must be
legible on its own.

**Independent Test**: Can be tested by reading the findings write-up alone and confirming it states
real numbers for both classes on both evaluation sets, plus two separate, independently reasoned
promote/don't-promote recommendations.

**Acceptance Scenarios**:

1. **Given** the experiments in User Stories 1 and 2 have both run, **When** the findings are
   written up, **Then** the write-up states Hit Rate@3/source accuracy/evidence completeness for
   both configurations, for both classes, on both evaluation sets, not just the previously-missed
   subsets.
2. **Given** one class's constrained boost regresses a previously-correct question while the other
   class's does not, **When** the findings are written up, **Then** the write-up recommends against
   promoting the regressing class while still recommending promotion for the other, if that other
   class meets its own success criteria — the two decisions are never bundled into one verdict.

---

### Edge Cases

- What happens when a narrative candidate's score is close to a table candidate's, but no candidate
  from the same filing as that table candidate exists in the narrower pool at all? The constraint
  simply prevents a promotion in this case — the original ranking (table candidate ahead) is left
  unchanged, exactly as if the boost were off for that comparison. The constraint only ever removes
  promotions it would otherwise make; it never invents a new one.
- What happens to the existing (not-promoted) `narrative_boosted` mode's code from `002`? This
  feature narrows that mode's own boost rule in place — it does not introduce a third, separately
  named mode. The already-shipped, already-tested mode gains one more condition; `mode="fixed"`
  remains the unchanged default either way.
- What happens if `mdna_extract` meets its promotion success criteria but `us_sec_10k_filing` does
  not (or vice versa)? Each class's manifest entry is updated independently — one class's
  non-promotion is never a reason to withhold promotion for the other, and neither is a prerequisite
  for the other's decision.
- What happens to document classes other than `mdna_extract` and `us_sec_10k_filing`? Out of scope —
  no other class's manifest entry, ingested data, or evaluation results are touched by this feature.
- What happens if a chunk's `source_document` metadata is missing or malformed for either class? The
  same-filing comparison MUST fail closed — treat it as "not the same filing" (no promotion), never
  as a wildcard match, so a data gap can only make the constraint more conservative, never less.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST add a same-filing constraint to the existing `narrative_boosted`
  search mode in `src/folio/store.py`: a narrative candidate MUST NOT be promoted ahead of a
  competing table candidate unless both candidates' `source_document` metadata identifies the same
  filing. This narrows the mode introduced in `002-metadata-based-retrieval`; it is not a new,
  separately named mode, and it does not alter `mode="fixed"` (the path FR-017 in
  `001-folio-evidence-pipeline` governs) in any way.
- **FR-002**: The system MUST compute `chunk_type` metadata ("table" or "narrative", per chunk) for
  `us_sec_10k_filing` during ingestion, using the same structural detection logic already used for
  `mdna_extract`, independent of and not gated by that class's `enrichment_enabled` setting —
  mirroring FR-001 of `002-metadata-based-retrieval`, which already established this independence
  for `mdna_extract`.
- **FR-003**: Computing or persisting `chunk_type` metadata for `us_sec_10k_filing` MUST NOT alter
  any chunk's `original_text` or the text that gets embedded — the embedding computed for a chunk
  MUST be identical whether or not this feature is enabled, exactly as `002`'s FR-002 already
  requires for `mdna_extract`.
- **FR-004**: The system MUST re-ingest `mdna_extract`'s five filings and `us_sec_10k_filing`'s four
  filings into the project's real production Pinecone index, under each class's unchanged,
  already-approved manifest settings (parser, chunking strategy, embedding model) — the only change
  introduced per class is `chunk_type` metadata and the constrained boost mode's availability.
- **FR-005**: The system MUST run the existing `folio evaluate` (golden) and
  `folio evaluate --held-out` commands, unmodified, against both the current baseline (`mode="fixed"`)
  and the same-filing-constrained `narrative_boosted` mode, separately for `mdna_extract` and for
  `us_sec_10k_filing`.
- **FR-006**: For each class, the system MUST report Hit Rate@3, source accuracy, and evidence
  completeness for both configurations — overall, and restricted to the subset of questions already
  identified in `EVALUATION_FINDINGS.md` as narrative-vs-table misses for that class.
- **FR-007**: Promoting the constrained boost as a class's new default MUST be decided independently
  per class: `mdna_extract` and `us_sec_10k_filing` are never promoted or withheld as a pair. Each
  class's decision MUST require a real, measured improvement on that class's miss subset with no new
  regression on any previously-correct golden or held-out question for that class — explicitly
  re-testing `002`'s own failure mode (a win traded for a new loss) MUST NOT recur for either class.
- **FR-008**: The system MUST record this experiment's full findings — methodology, before/after
  numbers for both classes on both evaluation sets, and a separate promote/don't-promote
  recommendation with reasoning per class — in `EVALUATION_FINDINGS.md`'s existing numbered-run
  format.
- **FR-009**: This feature MUST NOT reopen or invalidate FR-017 in `001-folio-evidence-pipeline` or
  any already-approved manifest setting for either class beyond what FR-007's promotion decision
  changes; the constrained boost mode remains additive and explicitly selected unless and until
  promoted.

### Key Entities *(include if feature involves data)*

- **Same-filing constraint**: A narrowing condition added to the existing `narrative_boosted` boost
  rule — a promotion is only allowed when both the narrative and table candidate share the same
  `source_document` value. Not a new retrieval mode, metadata field, or configuration surface.
- **`chunk_type` metadata (us_sec_10k_filing)**: The same per-chunk "table"/"narrative" label `002`
  already defined for `mdna_extract`, now also computed and persisted for `us_sec_10k_filing`'s
  chunks at ingestion time, from that class's own structural block data.
- **Per-class experiment findings**: Two independent before/after result sets (one per class) and
  two independent promote/don't-promote recommendations, recorded together in one findings entry but
  never collapsed into a single combined verdict.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The experiment reports real Hit Rate@3, source accuracy, and evidence completeness for
  both the baseline and the constrained-boost configuration, on both the golden and held-out sets,
  for both `mdna_extract` and `us_sec_10k_filing` — eight complete sets of numbers, none estimated or
  simulated.
- **SC-002**: For `mdna_extract` specifically, HELDOUT-009 (the exact question `002`'s unconstrained
  boost broke) does not regress under the constrained boost, while the previously-fixed HELDOUT-004
  (or an equivalent previously-missed question) still improves — the specific failure mode this
  feature targets is shown directly resolved, not just theorized to be.
- **SC-003**: For each class independently, on the subset of questions already identified as
  narrative-vs-table misses, the constrained boost's Hit Rate@3 is measurably higher than that
  class's current baseline.
- **SC-004**: For each class independently, the constrained boost's Hit Rate@3 on that class's full
  golden set and full held-out set is not lower than its current baseline on either set — no class's
  fix trades a win on previously-missed questions for a new loss on previously-correct ones.
- **SC-005**: A written recommendation (promote or don't-promote, with reasoning) exists for each
  class independently and is reviewable independent of re-running any code — a future reader can
  understand both decisions from the write-up alone, and can tell that one class's decision did not
  determine the other's.

## Assumptions

- `mdna_extract`'s five filings, golden question set, and held-out question set, and
  `us_sec_10k_filing`'s four filings, golden question set (11Q), and held-out question set (16Q), are
  all reused unchanged — no new filings or questions are introduced by this feature.
- "Same filing" is determined by the `source_document` metadata field already stored on every chunk
  (the same field `folio search` and the existing evaluation harness already use for source
  accuracy) — no new document-identity concept is introduced.
- The specific boost margin and candidate-pool width `002` chose (`BOOST_MARGIN = 0.05`,
  `top_k * 4`) are reused unchanged for both classes unless this experiment's own results indicate
  otherwise; any change to those constants is a `plan.md`-level decision, not specified here.
- This feature does not reopen or invalidate FR-017 in `001-folio-evidence-pipeline`, nor the already
  -approved manifest settings for either class beyond FR-007's per-class promotion decision.
- If the constrained boost is not promoted for one or both classes (SC-004 isn't met), that is still
  complete, successful delivery of this feature — a negative result, reported honestly per class, is
  this project's existing standard (as `002`'s own non-promotion already demonstrated), not a
  failure of this feature.
- No change is made to any document class other than `mdna_extract` and `us_sec_10k_filing`, to the
  hosted web UI, or to any already-ingested data for other classes.
