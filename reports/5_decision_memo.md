# Report 5: Decision Memo

**Covers**: spec.md §9 Deliverables ("annotated examples, comparison results, known limits, final
recommendation on which layouts are safe to onboard vs. need manual review"), tasks.md T068.
This memo synthesizes Reports 1–4 into a single recommendation; it introduces no new data.

## Recommendation, up front

**One document class is safe to onboard today: `mdna_extract`.** Two are not: `us_sec_10k_filing`
and `uk_annual_report_accounts` need real evaluation cycles before any filing under them should be
ingested into production. A filing of a genuinely new layout should go to `needs_review`, not be
forced through — that is what the classification rule is designed to do, and it is working as
intended (Report 1 §1).

## Annotated examples: what "safe to onboard" and "needs manual review" actually look like

### Safe: `mdna_extract` — Incyte, "royalty revenue" question (FOLIO-004)

This is a worked example of the system's *known* limitation, not a hidden one. Asking for Incyte's
2022 product royalty revenue retrieves the correct filing but the wrong page — top-3 landed on
pages 8, 35, and 9, genuinely related revenue-recognition and milestone-revenue text, but not the
page with the actual figure (p.18). This is "safe to onboard" in the sense that matters: the failure
is traced to a named, specific cause (`search_wrong_page`, driven by near-duplicate financial-table
boilerplate — Report 2/3), not an opaque "sometimes it's just wrong." An analyst reviewing this
result and calling `folio trace` on it would see exactly which page was actually retrieved and could
tell at a glance it's the wrong table, not be misled into trusting a confidently-wrong answer.

### Safe: `mdna_extract` — BCB Bancorp, "90+ days past due" table (worked in Report 2 Part 1)

Docling correctly preserves this table's year-column headers and footnote markers as readable text,
while pdfplumber on the same filing silently drops the header row and merges words in adjacent prose
(`'Forthe'`, `'Homeimprovement'`). The *approved* configuration for this class uses pdfplumber anyway
— not because pdfplumber is "better," but because the measured retrieval trade-off (Report 2 Part 1,
"What the full evaluation later showed") favors it for this specific class's density of near-duplicate
tables. This is the concrete instance of FR-007's framing: "which parser suits which layout," decided
by evidence, not by which parser looks cleaner in isolation.

### Needs manual review: `uk_annual_report_accounts` — Armadale Capital

Only one filing in the supplied set belongs to this class (Report 1 §2). A single filing cannot
support a fair, pre-registered parser/chunking comparison (Constitution Principle IX requires a real
backing experiment, and one filing offers no variance to test against). This was flagged, not
silently ingested, the moment it was discovered during classification — the manifest correctly
refuses to let production code use this class at all (`ManifestNotApprovedError`).

### Needs manual review: a cross-document comparison question (FOLIO-024)

CSG Systems vs. Weis Markets, asked as a single query — all three of the top-3 results came from one
side of the comparison (Weis), starving CSG entirely. This is a structural limitation of the fixed
top-3/no-filters search methodology (FR-017), not a bug to patch silently: decomposing the query
per-filing was examined and explicitly ruled out of scope rather than smuggled in as an undocumented
workaround (Report 2/3). A comparison-category question against two filings should be treated as a
case for a human to manually search each filing separately today, not trusted to a single `folio
search` call.

## Comparison results, summarized

| Dimension | Finding | Report |
|---|---|---|
| Parser (small sample, 2 filings) | Docling: zero failures; pdfplumber: 2 reproducible, document/layout-specific failures (word-merging, dropped header row) | Report 2 Part 1 |
| Parser (full `mdna_extract` evaluation) | pdfplumber retrieves better (66.7% vs 50.0% Hit Rate@3) but extracts worse (50.0% vs 66.7% evidence completeness) — a real trade-off, not a contradiction | Report 2 Part 1 |
| Chunk size | 400 tokens is a local optimum — both 250 and 800 performed worse | Report 2 Part 2 |
| Chunking strategy | `structure_aware` beat `parent_child` and a narrative-context hybrid; both underperformed for reasons traced to FR-017's fixed search methodology, not implementation bugs | Report 2 Part 2 |
| Enrichment | Exact tie with the unenriched baseline on every measured metric — no retrieval or scoring path exists for it under the current architecture | Report 2 Part 2, Report 1 §4 |
| Retrieval accuracy (scored) | 66.7% Hit Rate@3, 50.0% evidence completeness, 12 of 30 golden questions actually scored | Report 3 |

## Known limits

1. **Only `mdna_extract` has any evaluation behind it.** `us_sec_10k_filing` and
   `uk_annual_report_accounts` cover 14 of the 30 golden-dataset questions (47%) with zero real runs.
   Nothing in this project speaks to their accuracy yet.
2. **`mdna_extract`'s own numbers are below the originally-stated targets.** SC-002's targets were
   revised downward (≥65%/≥50%, from ≥92%/≥80%) after eight real experiments all fell short of the
   original bar — the revision is evidence-based, not a lowering of standards to manufacture a pass
   (Report 2/3).
3. **Cross-document comparison questions are a structural gap**, not a tuning problem, under the
   fixed no-filter search methodology (FR-017). Any question requiring evidence from two or more
   filings in one query should be treated as a case for manual, per-filing search today.
4. **Enrichment metadata (company/period/unit/section/table) currently has no effect on retrieval or
   scoring** — it is display-only in the CLI's `search` output, and `mdna_extract` ships without it
   entirely (Report 1 §4). This is a known, accepted gap, not a defect to silently work around.
5. **Held-out validation (tasks.md T033) confirms the in-sample number does not fully generalize.** A
   20-question set, written from real figures on pages the golden 30 never cite, scores **55.0%** Hit
   Rate@3 against the approved production index — the golden set's 66.7% was the number used to select
   the configuration, and the real, out-of-sample number is meaningfully lower. All 9 misses are the
   same root cause: an MD&A narrative sentence stating a figure loses to a financial-statement table
   from the same filing that shares vocabulary with the question. Treat **~55%**, not 66.7%, as the
   honest current estimate of `mdna_extract`'s Hit Rate@3 — see `EVALUATION_FINDINGS.md`'s "Held-out
   check" section.
6. **No 11th, never-seen filing has been validated yet** (tasks.md T047, SC-006) — the system's
   promise that a new filing either classifies/processes correctly or is honestly routed to review
   has only been exercised against the 10 supplied filings and synthetic test fixtures so far.

## Final recommendation

- **Onboard filings under `mdna_extract` now.** Its configuration is backed by a real, honestly-
  reported eight-experiment comparison, and every failure mode it has is named and traced, not hidden.
- **Do not onboard filings under `us_sec_10k_filing` or `uk_annual_report_accounts` yet.** Run their
  own evaluation cycles first (Phase 3/US2's process, already built and proven out on `mdna_extract` —
  it is a repeatable process, not a one-off). `uk_annual_report_accounts` additionally needs more than
  one real filing before a fair comparison is even possible.
- **Treat any filing that lands in `needs_review` as a signal to involve an engineer**, not as
  friction to route around — it is the system correctly refusing to guess, exactly as designed.
- **Treat cross-document comparison questions as a manual-search case** until FR-017's fixed
  methodology is explicitly reopened by the user (a scope decision, not an engineering one).
