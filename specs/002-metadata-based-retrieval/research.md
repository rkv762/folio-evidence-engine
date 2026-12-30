# Phase 0 Research: Metadata-Based Retrieval Boosting for mdna_extract

## Unknown 1: How is "close" similarity score defined for the boost (spec.md FR-003)?

**Decision**: A fixed, documented additive margin on Pinecone's cosine-similarity score (range
roughly 0–1 for `llama-text-embed-v2` in practice): a "narrative" chunk is promoted above a "table"
chunk only if the narrative chunk's raw score is within `BOOST_MARGIN` (a module-level constant,
starting value `0.05`) of the table chunk's score. This is the simplest possible deterministic rule
that satisfies FR-003 ("documented, deterministic, explainable... not a black-box reranker").

**Rationale**: `EVALUATION_FINDINGS.md`'s own observation (already in the repo) is that misses cluster
in the 0.48–0.63 score range, while hits cluster near 0.9+ — i.e., the failure mode is specifically
"two plausible-looking candidates close together," not "the right answer scored low in absolute
terms." A margin-based rule targets exactly that situation and leaves a clearly-better table match
(one that beats every narrative candidate by more than the margin) alone, so the boost cannot turn a
real table-hit into a miss just because some narrative chunk exists.

**Alternatives considered**:
- *A fixed multiplicative boost applied unconditionally to every narrative chunk* (e.g. `score * 1.1`)
  — rejected: would also promote a narrative chunk that is a weak, generic match over a table chunk
  that is a strong, specific one, which risks exactly the SC-003 regression this feature's promotion
  criteria is designed to catch.
- *A learned/calibrated margin from the golden set* — rejected as out of scope: Principle IX requires
  the scoring rubric be written down before results are seen; tuning the margin against the same
  golden set used to score the experiment would not be a fair, pre-registered comparison. The margin
  is fixed before any evaluation run, not fit to it.

## Unknown 2: How wide should the pre-boost candidate pool be?

**Decision**: Fetch `top_k * CANDIDATE_MULTIPLIER` candidates from Pinecone (starting value
`CANDIDATE_MULTIPLIER = 4`, i.e. 12 candidates for the existing `top_k=3`), apply the FR-003 score
adjustment across that wider pool, then return the top `top_k` after adjustment.

**Rationale**: The boost can only promote a narrative chunk that was actually retrieved in the first
place. `EVALUATION_FINDINGS.md`'s per-question detail (FOLIO-004, FOLIO-007, FOLIO-008, FOLIO-014, and
the held-out misses) shows the correct narrative chunk is consistently retrieved — just outside the
top-3, not absent from a wider candidate set. A pool of 12 is a conservative starting point that keeps
Pinecone query cost negligible at this project's scale (hundreds of records per filing) while giving
the boost room to work; the exact multiplier is a tuning detail to confirm during implementation
against real retrieval, not a product requirement.

**Alternatives considered**:
- *Fetch the entire namespace and re-rank everything* — rejected: unnecessary cost and complexity for
  no expected benefit (a chunk scoring far below the existing top-3 is never going to be the right
  answer per the score-clustering observation above).

## Unknown 3: Where does `chunk_type` get computed, independent of `enrichment_enabled`?

**Decision**: A new, small, standalone function in `enrich.py` (not inside `enrich_chunk`, which is
entirely skipped when `enrichment_enabled=False` — see `pipeline.py:244`), using the same
`has_table` logic `enrich_chunk` already computes locally (block_type == "table" among a chunk's
source blocks) but exposed as its own callable so `pipeline.py` can call it unconditionally.

**Rationale**: Satisfies FR-001's explicit requirement that this label be independent of
`enrichment_enabled`, reuses already-proven, already-tested logic (the `has_table` check has been in
production since the original enrichment work) rather than re-deriving it, and keeps the change
minimal — no new parsing or classification logic, just a new entry point onto existing structural
detection.

**Alternatives considered**:
- *Turn on `enrichment_enabled` for `mdna_extract` and use the existing `enrichment["table_title"]`
  presence as the signal* — rejected: `enrichment_enabled=True` also triggers
  `contextualize_for_embedding`-style header prepending into the embedded text in some configurations,
  which is exactly the already-tried, already-failed mechanism (`EVALUATION_FINDINGS.md` runs #3/#7).
  Reusing `enrichment_enabled` as the gate would risk re-introducing that regression as a side effect,
  not isolate one variable (violates Principle IX).

All unknowns resolved; no `NEEDS CLARIFICATION` markers remain for Phase 1.
