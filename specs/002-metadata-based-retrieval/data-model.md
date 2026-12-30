# Phase 1 Data Model: Metadata-Based Retrieval Boosting for mdna_extract

## Entity: Chunk structural label (`chunk_type`)

A new, minimal Pinecone vector-metadata field, alongside the existing fields already written per
chunk (`document_id`, `filename`, `page_start`, `page_end`, `original_text`, etc. — see
`pipeline.py`'s record-building code).

| Field | Type | Values | Computed from |
|---|---|---|---|
| `chunk_type` | string | `"table"` \| `"narrative"` | Whether any of the chunk's source parsed blocks (`chunk.source_block_ids` resolved against `blocks_by_id`) has `block_type == "table"`. A chunk with any table-sourced block is `"table"`; a chunk with none is `"narrative"`. No third value. |

**Validation rule**: exactly one of the two values is always present — there is no "unknown"
state, since the underlying `block_type` data is already always available at the point chunks are
built (same precondition `enrich_chunk`'s existing `has_table` check already relies on).

**Relationships**: One `chunk_type` value per `Chunk`, independent of `enrichment` (the existing dict
field) and unaffected by whether `enrichment_enabled` is true or false for the document class.

**State transitions**: None — computed once at ingestion time from immutable source-block data, never
updated in place. A re-ingest after a manifest-version bump recomputes it fresh, same as every other
piece of chunk metadata.

## Entity: Retrieval mode

Not a stored/persisted entity — a parameter on `PineconeStore.search()` selecting between two
mutually exclusive behaviors:

| Mode | Behavior |
|---|---|
| `fixed` (existing, default) | Exactly today's behavior: query Pinecone for `top_k` nearest neighbors, return them in score order. Unchanged by this feature — FR-004. |
| `narrative_boosted` (new) | Query Pinecone for `top_k * CANDIDATE_MULTIPLIER` nearest neighbors (research.md Unknown 2); apply the FR-003 score adjustment (research.md Unknown 1: promote a `"narrative"` candidate above a competing `"table"` candidate when within `BOOST_MARGIN`); return the top `top_k` after adjustment. |

Selected explicitly by the caller (the evaluation harness, for this feature) — never a global
toggle, never inferred from the query text.

## Entity: Experiment findings entry

Not new code — a new numbered markdown entry in `experiments/04_evaluate/EVALUATION_FINDINGS.md`,
in the same format as the file's existing seven runs: what was tried, the real before/after numbers
on both evaluation sets (spec.md SC-001), the previously-miss-tagged subset's numbers (SC-002), and
a promote/don't-promote recommendation with reasoning (SC-004).
