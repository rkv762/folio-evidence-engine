# Quickstart: Validating the Metadata-Based Retrieval Boost Experiment

## Prerequisites

- The five `mdna_extract` filings already used for T033's held-out check are already ingested into
  the real production Pinecone index (`mdna_extract_v1` namespace) under the current manifest
  version — true today, no re-ingest of new filings needed.
- `PINECONE_API_KEY` set (same `.env` already used for every other command in this project).
- `tasks.md` for this feature is written and approved (Principle X) before any step below runs.

## Step 1 — Re-ingest with `chunk_type` metadata (no text/embedding change)

```bash
folio ingest --inbox inbox/ --manifest config/manifest.json
```

Expect: the same `completed`/`skipped` outcomes as today (idempotency is unaffected), but every
`mdna_extract` record in Pinecone now additionally carries `chunk_type: "table"` or `"narrative"` in
its metadata. Confirm with a direct Pinecone fetch on a few known record IDs (same pattern as this
project's own `trace`/backfill scripts) that `original_text` and the embedding vector are unchanged
from before this feature — this is the single most important check: FR-002 is violated if they
differ at all.

## Step 2 — Run both evaluation sets against the existing (unboosted) baseline

```bash
folio evaluate --class mdna_extract
folio evaluate --held-out --class mdna_extract
```

Expect: identical numbers to what's already recorded in `EVALUATION_FINDINGS.md` and README.md
(66.7%/50.0% golden, 55.0% held-out) — this is the "before" half of the comparison, and a mismatch
here means something other than `chunk_type` changed and the experiment is not isolating one
variable (Principle IX).

## Step 3 — Run both evaluation sets against the new boosted mode

```bash
folio evaluate --class mdna_extract --retrieval-mode narrative_boosted
folio evaluate --held-out --class mdna_extract --retrieval-mode narrative_boosted
```

(`--retrieval-mode` is new CLI surface for this feature — see `tasks.md` for exactly where it's
wired through `run_experiment` into `PineconeStore.search()`.)

Expect: four numbers (golden strict, golden accepted/completeness, held-out strict, held-out
completeness) that may differ from Step 2's.

## Step 4 — Score the previously-miss-tagged subset specifically

Using the existing per-question JSON output (`experiments/04_evaluate/mdna_extract_held_out.json`
and its golden-set equivalent) plus the question IDs `EVALUATION_FINDINGS.md` already names as
narrative-vs-table misses (FOLIO-004, FOLIO-007, FOLIO-008, FOLIO-014, and the 9 held-out misses),
compute Hit Rate@3 restricted to just that subset, for both Step 2 and Step 3's results.

## Step 5 — Write up the result

Add a new numbered entry to `EVALUATION_FINDINGS.md` (same format as the existing seven), stating:

- The four full-set numbers from Steps 2–3, and the subset numbers from Step 4
- Whether SC-002 held (subset improved) and whether SC-003 held (neither full set regressed)
- A plain promote/don't-promote recommendation — "don't promote" is a complete, valid outcome if
  SC-003 doesn't hold, same as this project's existing honest-negative-result standard

**This feature's deliverable is the write-up, not a changed production default.** Promoting
`narrative_boosted` to `mdna_extract`'s actual default namespace/config is a separate decision, to be
proposed only after this write-up exists, per Constitution Principle IX.
