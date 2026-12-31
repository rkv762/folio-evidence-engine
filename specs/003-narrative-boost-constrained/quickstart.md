# Quickstart: Validating the Same-Document-Constrained Narrative Boost Experiment

## Prerequisites

- Both classes' filings are already ingested into the real production Pinecone index
  (`mdna_extract_v1`: 5 filings; `us_sec_10k_filing_v1`: 4 filings) with `chunk_type` metadata
  already present on every record — verified in research.md Unknown 1, no re-ingestion needed.
- `PINECONE_API_KEY` set (same `.env` already used for every other command in this project).
- `tasks.md` for this feature is written and approved (Principle X) before any step below runs.
- `src/folio/store.py`'s `narrative_boosted` mode has the same-filing comparator change
  (research.md Unknown 2) implemented and unit-tested.

## Step 0 — Confirm the premise: no re-ingestion needed (one-time check, not per-run)

```bash
# Read-only: sample a few records from each namespace, confirm chunk_type is present
# and that original_text/embeddings are unaffected by this feature's code change.
```

Expect: `chunk_type` present on 100% of sampled records in both namespaces (already true today,
per research.md Unknown 1) — this step is a sanity check, not new ingestion.

## Step 1 — Run both evaluation sets, both classes, against the current baseline (`mode="fixed"`)

```bash
folio evaluate --class mdna_extract
folio evaluate --held-out --class mdna_extract
folio evaluate --class us_sec_10k_filing
folio evaluate --held-out --class us_sec_10k_filing
```

Expect: identical numbers to what's already recorded in `EVALUATION_FINDINGS.md` and `README.md` —
`mdna_extract`: 66.7%/55.0%; `us_sec_10k_filing`: 63.6%/31.2%. A mismatch here means something other
than the same-filing constraint changed and the experiment is not isolating one variable
(Constitution Principle IX).

## Step 2 — Run both evaluation sets, both classes, against the same-filing-constrained `narrative_boosted` mode

```bash
folio evaluate --class mdna_extract --retrieval-mode narrative_boosted
folio evaluate --held-out --class mdna_extract --retrieval-mode narrative_boosted
folio evaluate --class us_sec_10k_filing --retrieval-mode narrative_boosted
folio evaluate --held-out --class us_sec_10k_filing --retrieval-mode narrative_boosted
```

(No new CLI surface — `--retrieval-mode` and `--class` already compose today, per research.md
Unknown 4.)

## Step 3 — Confirm the targeted regression is actually fixed

Using the per-question output from Steps 1–2, confirm directly:

- `mdna_extract`'s **HELDOUT-009** (the exact question `002`'s unconstrained boost broke) is a hit
  again under the constrained mode, and **HELDOUT-004** (the question the unconstrained boost had
  fixed) is still a hit — both, not a trade of one for the other.
- `us_sec_10k_filing`'s **HELDOUT-US-001** and **HELDOUT-US-013** (the two questions spot-checked in
  the original held-out finding) are re-examined the same way.

## Step 4 — Score each class's previously-identified miss subset specifically

Using the existing per-question JSON output plus the question IDs `EVALUATION_FINDINGS.md` already
names as narrative-vs-table misses for each class, compute Hit Rate@3 restricted to just that subset,
for both Step 1 and Step 2's results, **per class, independently**.

## Step 5 — Write up the result — two independent decisions, one findings entry

Add a new numbered entry to `EVALUATION_FINDINGS.md` (same format as `002`'s), stating, for **each
class separately**:

- The four full-set numbers from Steps 1–2, and the subset numbers from Step 4
- Whether that class's SC-003 held (subset improved) and SC-004 held (neither full set regressed)
- A plain promote/don't-promote recommendation for that class alone — one class's result MUST NOT
  determine the other's recommendation

**This feature's deliverable is the write-up, not a changed production default.** Promoting the
constrained `narrative_boosted` mode to either class's actual default is a separate decision per
class, to be proposed only after this write-up exists, per Constitution Principle IX.
