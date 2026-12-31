# Phase 1 Data Model: Same-Document-Constrained Narrative Boosting

No new persisted fields. This feature reuses two fields that already exist on every chunk's Pinecone
vector metadata, for both `mdna_extract` and `us_sec_10k_filing` (research.md Unknown 1):

| Field | Type | Values | Already present? |
|---|---|---|---|
| `chunk_type` | string | `"table"` \| `"narrative"` | Yes, for both classes, computed by `002-metadata-based-retrieval` (see `specs/002-metadata-based-retrieval/data-model.md`) — no change. |
| `filename` | string | source PDF filename | Yes, present since `001-folio-evidence-pipeline` — this is the field "same filing" means (spec.md's descriptive term `source_document` refers to this existing metadata key, not a new one). |

## Entity: Same-filing constraint (comparator rule, not stored data)

Not a persisted entity — a change to how `PineconeStore.search(mode="narrative_boosted")` orders its
candidate pool before truncating to `top_k` (research.md Unknown 2):

| Comparison | Rule |
|---|---|
| Two candidates, same `filename` | Compared using today's existing `002` boost logic: a `"narrative"` candidate's score is treated as `score + BOOST_MARGIN` for ranking purposes only (its returned `score` field is never altered). |
| Two candidates, different `filename` | Compared using raw, unboosted `score` only — the boost is never applied across a filing boundary, by construction. |

**Validation rule**: for any two candidates `a` and `b`, if `a.filename != b.filename`, the boost
MUST NOT be the deciding factor in their relative order — this is the property SC-002/the HELDOUT-009
regression test (tasks.md) exists to prove.

**Relationships**: Depends only on `chunk_type` and `filename`, both already present on every
candidate `search()` already fetches — no new query, no new metadata read.

**State transitions**: None — purely a ranking-time computation inside `search()`, same as `002`'s
original boost; nothing is written back to Pinecone.

## Entity: Per-class experiment findings

Not new code — two independent findings sub-entries (one per class) added to
`experiments/04_evaluate/EVALUATION_FINDINGS.md`'s existing numbered-run format, each with its own
before/after numbers and its own promote/don't-promote recommendation (spec.md FR-007/FR-008,
User Story 3). Mirrors `002`'s own single-class findings entry, doubled and made independent per the
spec's edge case ("the two decisions are never bundled into one verdict").
