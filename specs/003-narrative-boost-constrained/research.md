# Phase 0 Research: Same-Document-Constrained Narrative Boosting

## Unknown 1 — Does `us_sec_10k_filing` actually lack `chunk_type` metadata, as spec.md's Background assumes?

**Decision: No — it already has it. Verified directly against the live production index, read-only,
before writing this plan.**

`pipeline.py`'s record-building code (lines ~290-305) computes `chunk_type` for **every** document
class unconditionally — the comment there reads "002-metadata-based-retrieval FR-001: computed
unconditionally, not gated by entry.enrichment_enabled -- a structural fact, not an enrichment." This
was merged to `main` (`9399263`, 2026-12-30 21:18) **before** `us_sec_10k_filing`'s real production
ingestion (`1c38985`, 2026-12-30 22:34) — so by the time `us_sec_10k_filing`'s 4 filings were
actually ingested, the unconditional `chunk_type` computation was already active code.

Confirmed by a direct, read-only Pinecone query (`describe_index_stats` + sampled `index.query()`
calls against `us_sec_10k_filing_v1`, no mutation): 2472 vectors in the namespace, zero sampled
candidates missing `chunk_type` across 20 random queries × top-10 each (200 candidates checked), with
both `"narrative"` and `"table"` values actually present. Same check against `mdna_extract_v1`
confirms the field is present there too (expected — it was re-ingested as part of `002`).

**Rationale**: `spec.md`'s Background section describes the state of the world as reasonably believed
*before* this investigation (enrichment-gated code only ever existed for `mdna_extract` historically).
The unconditional-computation fix landed as part of `002` itself and simply hadn't been noticed to
already cover `us_sec_10k_filing` too, since no one had queried that namespace's metadata for this
field specifically until now.

**Impact on scope**: `spec.md`'s FR-002/FR-003 (compute and persist `chunk_type` for
`us_sec_10k_filing`, without altering embedded text) describe a required *outcome*, and that outcome
is already true in production today — no new code in `enrich.py` or `pipeline.py` is needed to
satisfy it. FR-004's re-ingestion requirement is satisfied by *verification against the existing
production state* rather than by running `folio ingest` again: re-ingesting would not produce any
different result (same parser, same chunking strategy, same manifest version, same source PDFs), so
it would only add Pinecone write/read-back cost and risk without changing anything. `tasks.md` will
reflect this: a verification task (confirm `chunk_type` present and correctly split for both classes,
confirm `original_text`/embeddings unchanged) replaces a re-ingestion task for `us_sec_10k_filing`.

**Alternatives considered**: Re-ingest anyway "to be safe." Rejected — Principle III (Idempotent,
Auditable Pipeline) means re-running `folio ingest` against unchanged source PDFs under an unchanged
manifest version is a no-op by design (the pipeline's own idempotency check would report
`already_ingested`/`skipped`), so it would prove nothing beyond what the direct metadata query above
already proves, at the cost of an unnecessary production write.

## Unknown 2 — How exactly should the same-filing constraint be implemented?

**Decision**: Replace the existing scalar "boost-then-sort" ranking in
`PineconeStore.search(mode="narrative_boosted")` with a **pairwise-comparator sort**: two candidates
are compared using the existing `BOOST_MARGIN`-adjusted scores (current behavior) **only when they
share the same `filename`**; candidates from different filenames are always compared on their raw,
unboosted scores, so the boost can never be the reason a candidate from one filing outranks a
candidate from a different filing.

Concretely: `sorted(candidates, key=..., reverse=True)` (today's implementation) is replaced by a
custom comparator passed through `functools.cmp_to_key`:

```text
def _compare(a, b):
    if a["metadata"].get("filename") == b["metadata"].get("filename"):
        return _boosted_score(a) - _boosted_score(b)   # today's existing boost logic, same-filing only
    return a["score"] - b["score"]                      # different filing: raw score, boost never applies
```

This is the minimal change that satisfies spec.md FR-001 exactly as worded ("a narrative candidate
MUST NOT be promoted ahead of a competing table candidate unless both candidates' `source_document`
metadata identifies the same filing") while reusing every other piece of `002`'s already-tested
mechanism (`BOOST_MARGIN`, `CANDIDATE_MULTIPLIER`, the `chunk_type` field itself) unchanged.

**Rationale**: This directly targets the exact bug HELDOUT-009 demonstrated — a CSG Systems narrative
chunk (different filing) out-ranking BCB Bancorp's own table chunk purely because its boosted score
happened to be numerically close. A same-filing comparator makes that specific cross-filing
comparison impossible by construction, without touching the within-filing boost behavior that
HELDOUT-004 showed working correctly.

**Alternatives considered**:
- *Filter the candidate pool to one filing before boosting* — rejected: the existing mode must stay
  useful for a caller like the evaluation harness, which queries without knowing in advance which
  filing's table candidate it's competing against; filtering would require restructuring the caller,
  not just `search()`.
- *Only boost when at least one same-filing table candidate exists anywhere in the pool* (a coarser,
  non-pairwise check) — rejected: this still permits a narrative candidate's *boosted* score to beat
  a *different*-filing table candidate's raw score in the final global sort, which is exactly the
  HELDOUT-009 failure mode; it only gates *whether* boosting is attempted, not *who* the boost is
  compared against.

## Unknown 3 — Is a new, separately-named retrieval mode needed, or does this narrow the existing `narrative_boosted` mode in place?

**Decision**: Narrow `mode="narrative_boosted"` in place — no third mode name, no new
`PineconeStore.search()` parameter.

**Rationale**: `002`'s `narrative_boosted` mode was never promoted to any class's default — it exists
in the codebase, tested, available, explicitly opt-in. Adding the same-filing constraint is a strict
narrowing of when it promotes a candidate (it can now promote in a subset of the cases it used to),
never a loosening, so every existing caller that explicitly requests `narrative_boosted` keeps
getting a safer version of the same named behavior, consistent with spec.md's own framing ("this
narrows the mode introduced in `002`; it is not a new, separately named mode"). `mode="fixed"`
remains completely untouched either way.

**Alternatives considered**: A new `mode="narrative_boosted_same_filing"` — rejected as unnecessary
API surface for a strict safety narrowing of an already-not-promoted, already-opt-in mode; it would
also force `cli.py`'s `--retrieval-mode` validation and every caller to track two experimental modes
instead of one.

## Unknown 4 — Does the CLI need any new surface for this feature?

**Decision**: No. `folio evaluate --retrieval-mode narrative_boosted` (and `--class`) already exist
(`cli.py`, wired through `run_experiment`'s `retrieval_mode` parameter into `PineconeStore.search()`)
and already work for any document class, not just `mdna_extract` — `--class us_sec_10k_filing
--retrieval-mode narrative_boosted` requires zero new CLI code.

**Rationale**: Confirmed by reading `cli.py` (`retrieval_mode` option, lines ~264-279) and
`evaluate.py`'s `run_experiment(..., retrieval_mode=...)` signature — neither is `mdna_extract`-
specific; `document_class_filter` is already a separate, orthogonal parameter.

## Unknown 5 — What does "promoted as a class's new default" concretely mean for `config/manifest.json`?

**Decision**: Unchanged from `002`'s own precedent — a class's manifest entry would need a field
recording that `narrative_boosted` (same-filing-constrained) is the retrieval mode production callers
should use, analogous to how `parser`/`chunking_strategy`/`enrichment_enabled` already record that
class's approved configuration. This feature's own scope (per spec.md) stops at the written
recommendation (FR-008); any actual manifest edit promoting a mode to default is explicitly a
*separate, later* decision per spec.md's Edge Cases and Assumptions, exactly as `002` treated it.
No manifest schema change is anticipated or needed by this feature itself.
