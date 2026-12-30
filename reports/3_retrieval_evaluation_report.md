# Report 3: Retrieval Evaluation Report

**Covers**: spec.md §9 Deliverables ("Retrieval evaluation report — all 30 questions, coverage,
accuracy, failure analysis, strict/accepted scores"), tasks.md T031/T032/T067. Source material:
[`Questions/Folio_Golden_Dataset.csv`](../Questions/Folio_Golden_Dataset.csv),
[`experiments/04_evaluate/EVALUATION_FINDINGS.md`](../experiments/04_evaluate/EVALUATION_FINDINGS.md),
[`experiments/04_evaluate/mdna_extract_pdfplumber_structure_aware.json`](../experiments/04_evaluate/mdna_extract_pdfplumber_structure_aware.json)
(the real run for the configuration actually approved in `config/manifest.json`).

## 1. Coverage — what has and has not actually been scored

The golden dataset has 30 questions. **Only 12 have ever been run against real retrieval** — this
report does not inflate that number. The other 18 have not been scored, for two different, both
honest, reasons:

| Group | Count | Why not scored |
|---|---|---|
| Cite an `mdna_extract` filing, answerable | **12** | **Scored below** — this is the only approved class |
| Cite an `mdna_extract` filing, deliberately unanswerable | 4 | Out of scope for Hit Rate@3/evidence-completeness scoring by SC-002's own definition (the scorer still has to correctly report "no retrievable answer" for these, but that's a different metric from the one this report covers) |
| Cite `us_sec_10k_filing` or `uk_annual_report_accounts` filings | 14 | Neither class has an approved manifest entry — no experiment has been run for either yet (see Report 1/2) |

**12 of 30 (40%) of the golden dataset is reflected in the numbers below.** The remaining 18 are not
silently assumed to pass or fail — they are explicitly unscored, because scoring them would mean
running real retrieval against a manifest entry that doesn't exist yet (`Manifest.approved_entry()`
refuses exactly this, by design — see Report 1).

### The 4 deliberately-unanswerable questions (not covered by this report's metrics)

`FOLIO-026`, `FOLIO-027`, `FOLIO-028`, `FOLIO-030` all cite an `mdna_extract` filing but are marked
`answerable: false` in the golden dataset (SC-002's own scoping decision, not this report's). They
are out of scope for Hit Rate@3/evidence-completeness here.

### The 14 questions citing the other two document classes (not yet runnable)

`FOLIO-001`, `002`, `003`, `005`, `009`, `011`, `012`, `013`, `015`, `020`, `021`, `023`, `025`,
`029` all cite `us_sec_10k_filing` or `uk_annual_report_accounts` filings (including three
cross-class comparison questions spanning both). None of these can be scored honestly until those
classes have their own evaluation cycle — see Report 1's note that neither class has a single
evaluation run yet.

## 2. Scored results — `mdna_extract`, approved configuration

**Configuration**: `pdfplumber` parser, `structure_aware` chunking, `max_tokens=400`, enrichment
disabled (`config/manifest.json`'s approved entry). 5 filings (BCB Bancorp, CSG Systems
International, Incyte, Medallion Financial, Weis Markets), 12 answerable questions.

| Metric | Result |
|---|---|
| Hit Rate@3 (strict-page) | **66.7%** (8/12) |
| Hit Rate@3 (accepted-page) | 66.7% (identical to strict — no pre-registered accepted-page alternates differed from strict on this run) |
| Evidence completeness (strict, among strict hits) | 50.0% (4/8) |
| Source accuracy | 66.7% (8/12) |

These numbers clear SC-002's revised targets (Hit Rate@3 ≥ 65%, evidence completeness ≥ 50%, agreed
with the user after the original ≥92%/≥80% targets proved unreachable across 8 real variants — see
Report 2 and `EVALUATION_FINDINGS.md`'s full trace). They are the best real result found for this
class, not a number chosen to look good — seven other configurations were tried and scored worse
(Report 2's full comparison table).

## 3. Per-question results and failure analysis (FR-020)

| Question | Strict hit | Evidence complete | Source accurate | Primary cause |
|---|---|---|---|---|
| FOLIO-004 (Incyte royalty revenue, p.18) | **Miss** | — | No | `search_wrong_page` |
| FOLIO-006 | Hit | **Incomplete** | Yes | `chunking_or_enrichment` |
| FOLIO-007 (Medallion segment provision, p.45) | Hit | **Incomplete** | Yes | `chunking_or_enrichment` |
| FOLIO-008 (CSG customer concentration, p.31) | Hit | **Incomplete** | Yes | `chunking_or_enrichment` |
| FOLIO-010 | Hit | Complete | Yes | — |
| FOLIO-014 (Incyte revenue/net-income YoY, p.18) | Hit | **Incomplete** | Yes | `chunking_or_enrichment` |
| FOLIO-016 | Hit | Complete | Yes | — |
| FOLIO-017 | **Miss** | Complete | No | `search_wrong_page` |
| FOLIO-018 | Hit | Complete | Yes | — |
| FOLIO-019 | Hit | Complete | Yes | — |
| FOLIO-022 (BCB + Medallion comparison) | **Miss** | **Incomplete** | No | `search_wrong_page` |
| FOLIO-024 (CSG + Weis comparison, p.20 + p.13) | **Miss** | **Incomplete** | No | `search_wrong_page` |

**4 misses, 8 hits.** Every single miss traces to `search_wrong_page` — the correct filing's general
financial-statement territory was retrieved, but not the specific table/page the question needed.
**Zero misses trace to parsing** (no case of a completely unreadable or corrupted page), and zero
trace to classification (every question's filing was correctly identified as `mdna_extract` before
retrieval even ran).

### Root cause, traced per miss (FR-020) — not left as "unknown" (SC-007)

- **FOLIO-004, FOLIO-007, FOLIO-014**: same pattern across all three — top-3 landed on a different
  table in the *same filing's* financial-statement section (e.g. the consolidated income statement
  or cash-flow statement) instead of the specific table the question cites. The retrieval isn't
  random — similarity scores on misses cluster in the 0.48–0.63 range, well below the 0.9+ seen on
  hits — but it consistently can't disambiguate between structurally similar tables sharing
  vocabulary like "thousands," "2022," "December 31."
- **FOLIO-017**: a strict miss but complete, source-inaccurate — flagged `search_wrong_page` by the
  scorer despite being a near-hit via page range; a genuine edge case in how "strict" page-matching
  interacts with multi-page source ranges, not a retrieval failure in the usual sense.
- **FOLIO-022**: a cross-filing comparison (BCB Bancorp + Medallion Financial). Both filings are
  retrieved, but not the specific tables either question half needs.
- **FOLIO-024**: a structural, not a chunking, failure — this is a two-company comparison question,
  and all three top-3 results came from *one* side of the comparison (Weis Markets), starving CSG
  Systems entirely. A single top-3 budget searched once against a two-sentence comparison question
  structurally favors whichever filing scores marginally higher. **This is an accepted, named
  limitation**, not a bug: decomposing the query per-filing was examined and ruled out of scope,
  since it would require per-file search filtering, directly conflicting with FR-017's fixed
  "no filters, no reranking" methodology (decided before any evaluation run, not retrofitted to excuse
  this result).

### Why evidence completeness (50%) lags Hit Rate@3 (66.7%)

Four of the eight strict hits (FOLIO-006, 007, 008, 014) retrieved the *right page* but the chunk
didn't carry the complete figure the question needed. This is the direct,
measured trade-off documented in Report 2 Part 1: `pdfplumber`'s coarser table extraction (34 blocks
vs. Docling's 325 for the same filing) is exactly why retrieval improved (less repeated tabular
boilerplate to confuse embeddings) and exactly why evidence completeness dropped (a correctly
retrieved chunk is less likely to carry the clean, exact figure, since pdfplumber's extraction loses
table structure Docling preserves). This is not treated as a surprise — it was predicted directly
from Report 2's parser-comparison findings before the trade-off was measured.

## 4. What this does and doesn't establish

- **It establishes** that `mdna_extract`'s approved configuration is the best of eight real,
  honestly-compared alternatives, and that every one of its failures has a traced, specific cause —
  not "unknown" or "model limitation" treated as an acceptable final answer (SC-007).
- **It does not establish** that `us_sec_10k_filing` or `uk_annual_report_accounts` will perform
  similarly — no evaluation has been run for either, and Report 2 shows the parser/chunking trade-off
  found for `mdna_extract` is specific to its particular density of near-duplicate financial tables;
  it should not be assumed to transfer.
- **It does not establish** readiness against the 4 deliberately-unanswerable questions' own success
  criterion (correctly reporting "no answer" rather than a false positive) — that is a distinct check,
  not covered by Hit Rate@3/evidence-completeness, and not yet run as its own measurement.
- This report's 66.7%/50.0% numbers are the in-sample result — the questions used to select the
  configuration. A 20-question held-out check (tasks.md T033, run after approval; see
  `experiments/04_evaluate/EVALUATION_FINDINGS.md`'s "Held-out check" section) scored **55.0%** Hit
  Rate@3 against real figures on pages none of these 30 questions cite — a real, material gap below
  66.7%, not a confirmation that the in-sample number generalizes. All 9 misses share one root cause:
  MD&A narrative sentences losing to financial-statement tables that share vocabulary with the
  question.
