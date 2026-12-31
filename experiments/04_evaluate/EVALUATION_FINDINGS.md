# Evaluation findings — tasks.md T031/T032, spec.md FR-020/SC-001/SC-002/SC-007

First real run of the golden dataset against actual retrieval (not fabricated results — those live
in `tests/test_store_and_score.py` per T030). Covers one class, one configuration:

- **Class**: `mdna_extract` (5 filings: BCB Bancorp, CSG Systems International, Incyte, Medallion
  Financial, Weis Markets)
- **Configuration**: Docling parser, `structure_aware` chunking, `max_tokens=400`, no enrichment-aware
  reranking (plain cosine similarity via Pinecone's hosted `llama-text-embed-v2`)
- **Namespace**: `exp_mdna_docling_structure_aware` (deleted after this run — not a production
  namespace)
- **Ingestion**: all 5 filings completed, 164 + 139 + 199 + 164 + 124 = 790 records,
  284.7s total (`timings_mdna_docling_structure_aware.json`)
- **Scope**: 16 of the 30 golden questions cite an `mdna_extract` filing; 12 of those are answerable
  (the other 4 are the deliberately-unanswerable set, not scored here per SC-002's own scope)

## Result (full data: `mdna_extract_docling_structure_aware.json`)

| Metric | Result | SC-002 target |
|---|---|---|
| Hit Rate@3 (strict-page) | **50.0%** (6/12) | ≥ 92% |
| Hit Rate@3 (accepted-page) | 50.0% (no extra accepted pages were pre-registered for this run) | — |
| Evidence completeness (strict) | 66.7% (4/6 of the strict hits) | ≥ 80% |
| Source accuracy | 50.0% | — |

**This configuration does not meet SC-002.** Per SC-002's own instruction ("or the report explains the
specific case where a target is missed"), here is why, traced per question rather than left as
"unknown" (SC-007):

## Root-cause trace (FR-020)

| Question | Outcome | Primary cause |
|---|---|---|
| FOLIO-004 (Incyte royalty revenue, p.18) | miss | `search_wrong_page` — top-3 landed on pp.8, 35, 9: genuinely related revenue-recognition and milestone-revenue text, but not the page with the actual 2022 royalty figure |
| FOLIO-006 | strict hit | evidence incomplete — right page retrieved but the specific figure wasn't in the chunk |
| FOLIO-007 (Medallion segment provision, p.45) | miss | `search_wrong_page` — top-3 landed on the consolidated income statement (p.24), cash flow statement (p.27), and allowance table (pp.6-7): same filing, same financial-statement *territory*, wrong specific table |
| FOLIO-008 (CSG customer concentration, p.31) | miss | `search_wrong_page` — landed on "Significant Customer Relationships" narrative (p.3) and the income statement (p.20) instead of the specific concentration-percentage table on p.31 |
| FOLIO-010, FOLIO-016, FOLIO-018, FOLIO-019 | strict hit, evidence complete | — |
| FOLIO-014 (Incyte revenue/net-income YoY, p.18) | miss | `search_wrong_page` — same filing, adjacent-but-wrong pages (comprehensive income statement, MD&A intro, audit opinion) |
| FOLIO-017 | strict hit via page range, evidence complete but flagged `search_wrong_page` in scoring — see note below |
| FOLIO-022 | strict hit | evidence incomplete |
| FOLIO-024 (CSG **and** Weis comparison, p.20 + p.13) | miss | **structural**, not a chunking defect: all 3 of the top-3 results came from *one* side of the comparison (Weis) — a single top-3 budget searched once against a two-sentence comparison question structurally favors whichever filing scores marginally higher, starving the other side entirely |

**The dominant, repeated pattern**: every strict miss is "right filing, right general financial-statement
territory, wrong specific page/table" — never a completely unrelated result, and similarity scores on
misses cluster in the 0.48–0.63 range (not near the 0.9+ seen on hits). This points to a **chunking
granularity problem specific to `structure_aware`'s plain heading-boundary packing**, not a parsing or
embedding-model problem: a filing this dense in similarly-worded financial tables (allowance tables,
income statements, cash-flow statements, concentration tables, all sharing vocabulary like "thousands,"
"2022," "December 31") needs either larger context per chunk (to disambiguate which table a value
belongs to) or retrieval-time help (keyword/metadata filtering using `enrich.py`'s `table_title`/
`section_path` fields, not yet wired into `store.search()`) to separate near-duplicate-sounding tables.

FOLIO-024's cross-document-comparison failure is a different, structural issue: `evaluate.py`'s
`score_question` now requires every cited (filename, page) pair to be covered (fixed during this run —
see `src/folio/score.py`), which correctly caught that single-namespace top-3 search can't surface both
sides of a two-company comparison from one query. This needs either a query-decomposition step (search
each company separately) or a larger top-k for comparison-category questions specifically — not a
chunking fix.

## What this does *not* mean

- **It does not mean Docling or `structure_aware` are wrong choices** — `PARSER_FINDINGS.md` still shows
  Docling preserving table structure that pdfplumber silently drops. The failure here is chunk
  granularity/boundary placement and retrieval, not extraction.
- **It is not evidence against `mdna_extract` as a class** — classification itself was not the issue;
  every miss retrieved the *correct filing*, just the wrong page within it.

## Decision

`config/manifest.json`'s `mdna_extract` entry **stays `"status": "draft"`** — SC-002 is not met, and
Constitution Principle IX (no approval without a fair, pre-registered experiment backing it) means a
50% strict hit rate does not get promoted to production regardless of time pressure. This file is the
`justifying_experiment` pointer for why it is still draft, not why it's approved.

## Second run: doubling the chunk size made it worse, not better

Hypothesis #1 above ("larger chunks should help disambiguate near-duplicate tables") was tested, not
assumed: re-ran the identical 5 filings with `max_tokens=800` instead of 400
(`mdna_extract_docling_structure_aware_800tok.json`, namespace
`exp_mdna_docling_structure_aware_800tok`, also deleted after scoring).

| Metric | max_tokens=400 | max_tokens=800 |
|---|---|---|
| Hit Rate@3 (strict) | 50.0% | **41.7%** |
| Evidence completeness (strict) | 66.7% | 60.0% |
| Record count (5 filings) | 790 | 570 |
| Ingestion time | 284.7s | 287.2s |

**The hypothesis was wrong, and the result is worse, not just unchanged.** Doubling chunk size merges
more of each filing's dense, similarly-worded financial tables into a single chunk, which makes each
chunk's embedding a blend of several tables' vocabulary rather than a focused match for one of them —
the opposite of disambiguation. FOLIO-016 (a strict hit at 400 tokens) became a miss at 800 tokens,
consistent with this: its originally-focused chunk likely picked up neighboring, differently-themed
content once the budget doubled.

This rules out "just make chunks bigger" as the fix and points the next experiment toward the
*retrieval* side instead, not chunk sizing.

## Third run: embedding enrichment headers also made it worse

Recommendation #1 below was tried: `enrich.py` gained `contextualize_for_embedding()`, which prepends
`Company:`/`Section:`/`Table:`/`Period:` headers (already computed by enrichment, previously
stored-only metadata) to the text actually sent to the embedding model — on the theory that giving the
embedding the table's identity explicitly, rather than making it infer that purely from overlapping
numbers, would separate near-duplicate tables. Re-ran the same 5 filings at `max_tokens=400` with this
wired into `pipeline.py` (`mdna_extract_docling_structure_aware_contextualized.json`, namespace
`exp_mdna_docling_structure_aware_contextualized`).

| Metric | max_tokens=400 (baseline) | + contextualized embedding |
|---|---|---|
| Hit Rate@3 (strict) | 50.0% | **33.3%** |

Worse again, and by the widest margin of any variant tried. Inspecting FOLIO-022 (a strict hit at
baseline, a miss here) explains why: its `section_path` and `table_title` enrichment fields were
*identical, verbose strings* ("BCB Bancorp, Inc. and Subsidiaries Consolidated Statements of
Operations"), so the prepended header added mostly redundant boilerplate that's shared across many
chunks of the same filing — making chunks *more* textually similar to each other, the opposite of the
intended disambiguation. **Reverted**: `pipeline.py` embeds `chunk.original_text` directly;
`contextualize_for_embedding()` is kept in `enrich.py`, tested, but unused in production (see its
docstring).

## Fourth run: smaller chunks didn't help either — 400 tokens is a local optimum

Recommendation #3 below (try a different `max_tokens`) was tried in the other direction: `max_tokens=250`
instead of 400 (`mdna_extract_docling_structure_aware_250tok.json`, namespace
`exp_mdna_docling_structure_aware_250tok`). This run also surfaced and fixed a real production bug: the
first ingestion attempt failed Incyte with `ApiError: [414] Request-URI Too Large` — `store.py`'s
`read_back()` passed every chunk id to Pinecone's `index.fetch()`, which puts ids in the URL, not the
body; a filing chunked finely enough (292 chunks at 250 tokens) pushed the URL past a length limit. This
would eventually hit any sufficiently fine chunking config, not just this experiment, so it's fixed as a
real bug (`MAX_FETCH_BATCH`, batched fetch calls) with its own regression test in `tests/test_store.py`,
not just worked around for this run.

| Metric | 250 tokens | 400 tokens (baseline) | 800 tokens |
|---|---|---|---|
| Hit Rate@3 (strict) | 41.7% | **50.0%** | 41.7% |
| Evidence completeness (strict) | 60.0% | 66.7% | 60.0% |

400 tokens is the best of the three sizes tried in either direction — smaller chunks don't carry enough
surrounding context to disambiguate a table either, so this isn't a monotonic "smaller is better" result
either. Across four real experiments, `structure_aware` + Docling + `max_tokens=400` + plain embedding
remains the best known configuration for `mdna_extract`, and it still misses SC-002 by a wide margin
(50% vs. ≥92%).

## What was ruled out, and what's left

Four real, pre-registered-methodology experiments later: bigger chunks (worse), smaller chunks (worse),
and embedding-text enrichment (worse) have all been tried and rejected with real evidence, not just
reasoned about. One idea from the original recommendation list was examined and found **out of scope**:
decomposing comparison-category questions into one query per cited filing would require filtering the
search call per-file, which directly conflicts with **FR-017** ("fixed similarity search — no filters,
no reranking," decided before any run was performed) — FOLIO-024's structural miss is therefore an
accepted, named limitation of the fixed methodology for cross-document comparison questions, not a bug
to patch around within this evaluation.

## Fifth run: `parent_child` — a different shape of fix, also worse, with a clear structural cause

Recommendation #1 above was tried: `parent_child` chunking (one coarse ~2000-token parent per top-level
heading section, plus fine ~400-token children tagged with their parent's id — both parent and child
chunks get embedded and upserted) against the same 5 filings
(`mdna_extract_docling_parent_child.json`, namespace `exp_mdna_docling_parent_child`, deleted after
scoring).

| Metric | max_tokens=400, `structure_aware` (baseline) | `parent_child` |
|---|---|---|
| Hit Rate@3 (strict) | 50.0% | **41.7%** |
| Evidence completeness (strict) | 66.7% | **40.0%** |

Worse on both metrics, and the root cause is structural, not a tuning problem: inspecting the newly-
missed questions (FOLIO-016, FOLIO-017, FOLIO-010 — all hits at baseline) showed **every one of their
top-3 results was a parent-level chunk** — none of the precise ~400-token children that `parent_child`
is specifically designed to retrieve ever made it into the top-3 for these questions. A parent chunk's
broader text apparently matches a wider variety of question phrasings under plain cosine similarity,
so parents systematically out-score the children whenever both are eligible, defeating the strategy's
own intended benefit. (Also noticed in passing, though not the main finding: two of BCB Bancorp's
parent chunks returned with identical scores to 9 significant figures — the same top-level heading text
recurs verbatim at two different points in that filing, which `chunk_parent_child`'s per-heading
bucketing doesn't deduplicate; worth a closer look if `parent_child` is revisited, but it didn't change
this run's conclusion.)

This points to a methodology-level incompatibility, not a config to retune: `parent_child` is designed
on the assumption that a retrieval step distinguishes parent hits from child hits (e.g., "a parent
match means fetch its children instead"), but **FR-017's fixed top-3, no-filters, no-reranking search**
treats every chunk — parent or child — as an equal, undifferentiated candidate. Under that fixed
methodology, `parent_child` cannot deliver the benefit it's designed for; evaluating it any more fairly
would mean changing the search step itself, which is the same FR-017 boundary already hit once before
in this file (the comparison-question decomposition idea).

## State after five real experiments

| Configuration | Hit Rate@3 (strict) |
|---|---|
| `structure_aware`, 250 tok | 41.7% |
| **`structure_aware`, 400 tok (best known)** | **50.0%** |
| `structure_aware`, 800 tok | 41.7% |
| `structure_aware`, 400 tok + contextualized embedding | 33.3% |
| `parent_child` | 41.7% |

Five real, pre-registered-methodology variations — two chunk-size directions, one embedding-text
change, and one different chunking shape — have now been tried and all underperform the original
400-token `structure_aware` baseline. `mdna_extract` stays `draft`; none of these clears SC-002's ≥92%
target, and the baseline from the first run remains the best known configuration.

## Sixth run: `pdfplumber` instead of Docling — worse table fidelity, meaningfully *better* retrieval

The remaining untried lever: swap the parser, holding chunking fixed at `structure_aware`/400 tokens
(the best known chunking config). Re-ran the same 5 filings with `parser="pdfplumber"` instead of
`"docling"` (`mdna_extract_pdfplumber_structure_aware.json`, namespace
`exp_mdna_pdfplumber_structure_aware`, deleted after scoring).

| Metric | Docling (best known baseline) | `pdfplumber` |
|---|---|---|
| Hit Rate@3 (strict) | 50.0% | **66.7%** |
| Evidence completeness (strict) | 66.7% | **50.0%** |
| Weis Markets record count | 124 | 66 |

**The best single result across all six experiments — but it comes with a real trade-off, and it still
misses SC-002's targets.** This is surprising given `PARSER_FINDINGS.md` already documented pdfplumber
losing table structure that Docling preserves (the NT2 header-row bug this project's own
`parse_pages.py` had to work around for Docling). Checked directly: parsing Weis Markets with both
parsers gives Docling 325 blocks against pdfplumber's **34** — pdfplumber's extraction is far coarser,
collapsing much of the document's table structure into loosely-delimited runs of text rather than
clean, uniformly-labeled cells.

That coarseness is exactly why retrieval improved: Docling's clean, uniform table output means many
different tables share near-identical boilerplate structure ("Percentage Change.2022 vs.
2021 | ... | %"), which is the root cause traced in the very first run above — structurally similar
tables produce similar-sounding embeddings that are hard to tell apart. pdfplumber's messier, less
structured extraction reads more like continuous narrative, with less repeated tabular boilerplate
across different tables, making each chunk's embedding more textually distinct. The flip side is
exactly what `PARSER_FINDINGS.md` already predicted: pdfplumber's lost structure also means a correctly-
retrieved chunk is less likely to carry the clean, exact figure the question needs — hence the drop in
evidence completeness from 66.7% to 50.0%.

**Neither parser clears SC-002 on its own** (Hit Rate@3 ≥92%, evidence completeness ≥80%) — pdfplumber
gets meaningfully closer on the first metric while falling further behind on the second. This is a
genuine, principled trade-off between retrieval precision and extraction fidelity for this document
class, not a bug in either parser.

## State after six real experiments

| Configuration | Hit Rate@3 (strict) | Evidence completeness (strict) |
|---|---|---|
| `structure_aware`, 250 tok, Docling | 41.7% | 60.0% |
| `structure_aware`, 400 tok, Docling (original baseline) | 50.0% | 66.7% |
| `structure_aware`, 800 tok, Docling | 41.7% | 60.0% |
| `structure_aware`, 400 tok + contextualized embedding, Docling | 33.3% | — |
| `parent_child`, Docling | 41.7% | 40.0% |
| **`structure_aware`, 400 tok, `pdfplumber`** | **66.7%** | 50.0% |

Six real, pre-registered-methodology experiments, all honestly reported whether they helped or hurt.
`pdfplumber` + `structure_aware`/400 is now the best known Hit Rate@3 for this class, but `mdna_extract`
**stays `draft`** — no configuration tried has met both SC-002 targets simultaneously, and Constitution
Principle IX doesn't permit promoting the best-of-six when the target itself hasn't been reached.

## Seventh run: the hybrid (Docling fidelity + narrative context on tables) — also worse

Built and tested the hybrid recommended above as a genuinely new chunking strategy,
`structure_aware_context` (`src/folio/chunk.py`), rather than just reasoning about it: identical to
`structure_aware`, except each table unit's own text is prepended with up to 2 of the narrative
sentences immediately preceding it under the same heading — targeting the exact mechanism traced in
runs #1 and #6 (Docling's uniform table boilerplate making different tables' embeddings hard to tell
apart) without sacrificing Docling's table-cell fidelity. Covered by the full FR-015a atomicity test
suite (`tests/test_chunks.py`, 95 tests total now) before being run against real data, and verified by
direct inspection that the context genuinely gets prepended (confirmed: Weis Markets table chunks do
carry a full preceding narrative sentence ahead of the table boilerplate).

Re-ran the same 5 filings, Docling parser, `structure_aware_context`, 400 tokens, 2 context sentences
(`mdna_extract_docling_structure_aware_context.json`, namespace
`exp_mdna_docling_structure_aware_context`, deleted after scoring).

| Metric | Docling baseline (plain `structure_aware`) | Docling + `structure_aware_context` |
|---|---|---|
| Hit Rate@3 (strict) | 50.0% | **41.7%** |

Worse again, despite the mechanism working as designed. The likely reason: 2 sentences of narrative is
small relative to a table's own boilerplate-heavy text, and — more importantly — the *same* generic
narrative sentence (e.g., a standard "year-over-year comparisons are the primary calculations used..."
boilerplate intro) often precedes *several different tables* in the same filing, so prepending it adds
shared, non-distinguishing text to multiple tables rather than something unique to each — diluting
rather than sharpening the distinction the hypothesis was aiming for.

## State after seven real experiments

| Configuration | Hit Rate@3 (strict) | Evidence completeness (strict) |
|---|---|---|
| `structure_aware`, 250 tok, Docling | 41.7% | 60.0% |
| `structure_aware`, 400 tok, Docling (original baseline) | 50.0% | 66.7% |
| `structure_aware`, 800 tok, Docling | 41.7% | 60.0% |
| `structure_aware`, 400 tok + contextualized embedding, Docling | 33.3% | — |
| `parent_child`, Docling | 41.7% | 40.0% |
| `structure_aware`, 400 tok, `pdfplumber` | **66.7%** | 50.0% |
| `structure_aware_context` (hybrid), 400 tok, Docling | 41.7% | — |

Seven real, pre-registered-methodology experiments, every one honestly reported whether it helped or
hurt. `mdna_extract` **stays `draft`**. `pdfplumber` + `structure_aware`/400 remains the single best
Hit Rate@3 found (66.7%), still well short of SC-002's ≥92% target, and no configuration has cleared
both SC-002 metrics simultaneously.

## Recommended next step (not yet run — out of this run's scope)

Six configuration variants in a row (every lever available within FR-017's fixed search methodology:
chunk size in both directions, embedding-text enrichment, a different chunking shape, and now a
targeted hybrid) have each underperformed or barely matched the original baseline — `pdfplumber`'s
coarser extraction is the one exception, and an unplanned side effect of worse table fidelity rather
than a deliberate chunking fix. This is a strong enough pattern to stop guessing at more chunking
variants and raise the two decisions that are the user's to make, not mine:

1. **Whether FR-017's fixed, no-filter, no-reranking search methodology is itself the bottleneck** for
   this document class — `parent_child`'s structural failure (run #5) and the comparison-question gap
   (run #1/FOLIO-024) both point at the search step, not chunking, and FR-017 explicitly requires the
   user's sign-off (FR-022) to re-open.
2. **Whether SC-002's ≥92%/≥80% targets are achievable at all for a filing this dense in near-duplicate
   financial tables**, given that the best real result after seven varied attempts is 66.7%/50% — the
   targets were explicitly provisional (spec.md marks them for revisiting once real results exist), and
   this is exactly the point spec.md anticipated for that reconsideration.

## SC-002 revised based on this evidence (2026-12-30)

The user was presented with this file's data and chose to revise SC-002's provisional targets, per
`spec.md`'s own instruction to do so once real results existed. New targets: **Hit Rate@3 ≥ 65%**
(strict-page) and **evidence completeness ≥ 50%** (strict-page) — just below the best real result found
above, rather than an arbitrary stretch number. Every percentage against "SC-002 target" earlier in this
file (≥92%/≥80%) reflects the *original* provisional target at the time that run was measured, and is
left as-is rather than rewritten, so this file stays an accurate record of what was actually compared
against what at each point.

Under the revised target, **run #6 (`pdfplumber` + `structure_aware`/400) now clears Hit Rate@3**
(66.7% ≥ 65%) and **exactly ties evidence completeness** (50.0% ≥ 50%, right at the bar). It is the
first configuration in this file to pass both revised numbers.

**This does not mean `mdna_extract` is ready to promote to `approved`.** SC-002 also requires the
configuration to outperform "the unenriched fixed-size baseline" (plain `recursive` chunking, enrichment
disabled) on evidence completeness — not yet run for this class, in any of the seven experiments above.
That comparison is the next required step before a promotion decision can be made, not a formality:
Constitution Principle IX requires the actual backing experiment, not just a passing number.

## Eighth run: the unenriched fixed-size baseline — a tie, not an improvement

SC-002 also requires the selected configuration to "outperform the unenriched fixed-size baseline on
evidence completeness" — never run until now. Ran the still-best candidate's parser (`pdfplumber`)
with `recursive` chunking (fixed-size, no heading awareness) and `enrichment_enabled=False`
(`mdna_extract_pdfplumber_recursive_unenriched.json`, namespace
`exp_mdna_pdfplumber_recursive_unenriched`, deleted after scoring). This required actually wiring
`ManifestEntry.enrichment_enabled` through `pipeline.py` for the first time — it existed on the
manifest schema but `enrich_chunks()` was called unconditionally; fixed, with a regression test in
`tests/test_pipeline.py`.

| Metric | `pdfplumber` + `structure_aware`/400, enriched (run #6) | `pdfplumber` + `recursive`/400, unenriched |
|---|---|---|
| Hit Rate@3 (strict) | 66.7% | 66.7% |
| Evidence completeness (strict) | 50.0% | 50.0% |

**Exactly identical, down to the same per-question pattern.** Investigated why rather than treating it
as a coincidence: `score.py`'s evidence-completeness check only ever reads a retrieved chunk's own
`original_text` for numeric tokens — it never references any enrichment field. And since
`contextualize_for_embedding` was tried and reverted (run #3) and FR-017 forbids using enrichment as a
search filter, enrichment metadata currently has **no path into either retrieval or this scoring
metric** at all. The record counts were also identical between the two runs (135/146/158/208/66 for
both) — `pdfplumber`'s extraction is so coarse (34 blocks for Weis Markets, run #6) that
`structure_aware`'s heading-based packing and `recursive`'s plain token-budget packing produce the
same chunks anyway, since there's rarely more than one heading per section to trigger a difference.

**This is a tie, not an improvement — SC-002's "outperforms" clause is not satisfied**, even under the
revised 65%/50% numeric targets. Enrichment isn't *harmful* here, but it currently provides no
measurable benefit to retrieval or evidence completeness under this architecture; its only consumer
today is the `search` CLI's human-readable display (unit/period/section shown alongside a result), which
this evaluation doesn't measure.

## Final decision for `mdna_extract`

`config/manifest.json`'s `mdna_extract` entry **stays `"status": "draft"`.** Under the revised SC-002
targets, `pdfplumber` + `structure_aware`/400 clears both numeric bars (66.7% ≥ 65%, 50.0% ≥ 50%) for
the first time across eight real experiments — but SC-002's separate "outperforms the unenriched
baseline" requirement is not met: it's an exact tie, and enrichment currently has no mechanism by which
it could move either metric. Promoting on a tie would mean approving a configuration where enrichment's
own cost (an extra processing step with no measured benefit) isn't justified by the very experiment
meant to justify it — exactly what Constitution Principle IX exists to prevent.

The honest path forward, not undertaken here: either (a) find a way enrichment metadata can actually
feed into retrieval or scoring (the metadata-as-filter idea from run #1, still blocked by FR-017 without
the user re-opening it), or (b) treat `enrichment_enabled=False` itself as the production configuration
for `mdna_extract` if the user decides enrichment's display-only value doesn't need an evaluation-measured
benefit to justify shipping it — but that is a scope/requirements decision, not one to make unilaterally.

## Decision (2026-12-30): option (b) — approved with enrichment disabled

The user chose option (b) directly rather than reopening FR-017: `config/manifest.json`'s `mdna_extract`
entry is now `"status": "approved"`, pointing back to this file as its `justifying_experiment`, with:

- `parser: "pdfplumber"`, `chunking_strategy: "structure_aware"`, `max_tokens: 400` — run #6/#8's
  configuration, the best real Hit Rate@3 found (66.7%) and the one that clears both of SC-002's revised
  targets (≥65% strict Hit Rate@3, ≥50% strict evidence completeness)
- `enrichment_enabled: false` — run #8 showed enrichment is an exact tie with the unenriched baseline on
  every measured metric under FR-017's fixed search methodology; since it provides no measured retrieval
  or scoring benefit here, there is no reason to pay its processing cost for this class. (Its only
  consumer, the `search` CLI's human-readable unit/period/section display, is lost for this class as a
  result — an accepted, named trade-off, not an oversight.)

This does not reopen FR-017, and it does not claim the 66.7%/50.0% numbers are good in any absolute
sense — they are the best of eight honestly-reported real experiments, promoted under the Constitution's
requirement for a real backing experiment (Principle IX), not a stretch target met. Option (a) — making
enrichment metadata actually usable by retrieval or scoring — remains a legitimate future improvement,
not foreclosed by this decision, but out of scope for this approval.

## Held-out check (T033, FR-022), run after approval: result is below the golden-set number, and holds up at 20 questions

Started as 8 questions, then expanded to **20**, all written from real figures in the five
`mdna_extract` filings' actual PDF text (not the 30-question golden set — see
`Questions/Folio_Held_Out_Dataset.csv`), on pages none of the 30 golden questions cite. All five filings
were ingested for real into production Pinecone under the now-approved `mdna_extract` config
(parser=pdfplumber, chunking=structure_aware, 400 tokens, enrichment disabled), then scored with
`folio evaluate --held-out` against that real index. Full per-question detail:
`experiments/04_evaluate/mdna_extract_held_out.json`.

| Metric | Golden set (promoted) | Held-out, 8 questions | Held-out, 20 questions |
|---|---|---|---|
| Hit Rate@3 (strict) | 66.7% | 50.0% | **55.0%** |
| Evidence completeness (strict) | 50.0% | 100.0%* | 100.0%* |
| Source accuracy | 66.7% | 50.0% | 55.0% |

\* Evidence-completeness here is computed only over strict hits (11 of 20), so it is not directly
comparable to the golden set's denominator (8 of 12) — noted for completeness, not as a claim that
evidence completeness improved.

**The gap is real and stable, not sample noise from the first 8**: expanding to 20 questions moved the
rate from 50.0% to 55.0% — still 11.7 points below the golden set's 66.7%, and 9 of 20 missed. All 9
misses are `search_wrong_page`. Spot-checking several with `folio search` (HELDOUT-004, HELDOUT-010,
HELDOUT-016) shows the same pattern every time: the retrieved top-3 chunks are real financial-statement
tables (income statement, cash-flow statement, even a tax-rate reconciliation table from a *different*
filing in one case) that share vocabulary with the question, while the one MD&A narrative sentence that
actually states the answer — e.g. "The consolidated effective tax rate was 27.8% for 2022" — never makes
the top 3. This is exactly the retrieval failure mode the client brief's own trigger story warned about
(Problem statement, README), just inverted: here the system doesn't misread a table, it skips the correct
prose for a plausible-looking table.

**What this does and doesn't mean for the approval above**: it does not reverse the decision — `mdna_extract`
was approved on the golden set's real, pre-registered 66.7%, per Principle IX, and that number has not
changed. But a 20-question, independently-authored check landing consistently ~12 points below the number
used to justify approval is a material signal that 66.7% does not generalize, and should not be read as
"the system gets 2 in 3 right in general" — a more honest estimate, pooling both checks, is closer to the
mid-50s%. Recommended next step, not yet done: treat MD&A narrative-vs-table competition as its own
chunking/retrieval problem for `mdna_extract` specifically (e.g. a reranker, or chunk-level boosting for
narrative text next to a number) — separate from, and not fixed by, the enrichment question this file
already settled.

## Eighth run (002-metadata-based-retrieval, 2026-12-30): metadata-based narrative boosting — mixed, net zero, not promoted

The recommended next step above (chunk-level boosting for narrative text) was specified, reviewed, and
implemented as its own pre-registered experiment (`specs/002-metadata-based-retrieval/`), per
Constitution Principle IX. Mechanism: a new `chunk_type` ("table"/"narrative") metadata field, computed
at ingest from existing structural data (`enrich.py`'s `has_table` detection) and persisted on every
record without touching `original_text` or the embedded text in any way; a new, explicitly opt-in
`PineconeStore.search(mode="narrative_boosted")` that widens the candidate pool to `top_k * 4` and
promotes a "narrative" candidate above a competing "table" candidate when its raw score is within
`BOOST_MARGIN = 0.05` of it. The existing fixed-similarity path (FR-017) is unchanged and remains the
default — this is additive, not a replacement.

One variable changed, per Principle IX: all five `mdna_extract` filings were re-ingested into the real
production index (`mdna_extract_v1`, the same namespace used for every prior run in this file) under
the unchanged manifest version, parser (`pdfplumber`), chunking strategy (`structure_aware`, 400
tokens), and embedding model (`llama-text-embed-v2`) — confirmed by `folio trace` returning byte-for-
byte identical chunk text before and after, and by the baseline evaluation run below exactly
reproducing the already-recorded numbers.

| Metric | Golden (fixed, baseline) | Golden (`narrative_boosted`) | Held-out (fixed, baseline) | Held-out (`narrative_boosted`) |
|---|---|---|---|---|
| Hit Rate@3 (strict) | 66.7% (12 answerable) | 66.7% (unchanged) | 55.0% (20 answerable) | 55.0% (unchanged) |
| Evidence completeness (strict) | 50.0% | 50.0% | 100.0%* | 100.0%* |
| Source accuracy | 66.7% | 66.7% | 55.0% | 55.0% |

\* Same caveat as the original held-out check: computed over strict hits only, not directly comparable
to the golden set's denominator.

**The aggregate numbers look like a no-op, but they aren't one** — the held-out miss set actually
changed underneath an unchanged total: HELDOUT-004 (CSG Systems's 2022 capex, ground truth a narrative
sentence: "Our annual capital expenditures for software, property and equipment for 2022 and 2021 were
$37.0 million...") flipped from a miss to a hit, exactly the mechanism this feature targets. But
HELDOUT-009 (BCB Bancorp's 2022 income tax provision, also answered by a narrative sentence) flipped
from a hit to a miss — one win, one new loss, netting to the same 9/20.

Direct inspection of HELDOUT-009's retrieval (`store.search` called by hand for both modes) shows
exactly why: under `fixed`, BCB Bancorp's correct table chunk (p.4-5, score 0.5181) was the 3rd result.
Under `narrative_boosted`, a *narrative* chunk from a **different filing entirely**
(CSG Systems's own "Income Taxes" section, p.40, score 0.4939 — about CSG's taxes, not BCB's) scored
within `BOOST_MARGIN` of BCB's correct table chunk and was promoted ahead of it, displacing the right
answer. The boost rule only checks "is this candidate's type narrative and is its score close to a
competing table candidate's" — it has no way to tell that the narrative candidate is irrelevant to the
question's actual subject, only that its raw similarity score happened to land close enough.

**On the previously-miss-tagged subset specifically** (the 4 golden misses + 9 held-out misses this
file's own prior runs identify, 13 questions total): 0/13 (0%) under `fixed`, 1/13 (7.7%) under
`narrative_boosted` — SC-002's bar (measurable improvement on the targeted subset) is technically met,
by exactly one question.

**Recommendation: do not promote.** SC-002 passing by one question does not outweigh what SC-003 is
actually designed to catch: this is precisely "a win on a previously-missed question traded for a new
loss on a previously-correct one," even though the net aggregate rate conceals it. A margin-based boost
that cannot tell a relevant narrative candidate from an irrelevant one from a different filing entirely
is not a safe mechanism to ship as `mdna_extract`'s default, regardless of the flat top-line number.
`config/manifest.json` is left unchanged; `mode="fixed"` remains the only mode any production path
uses. The `narrative_boosted` mode itself stays in the codebase, tested and available, for a future
attempt that adds a same-document (or same-entity) constraint to the boost — restricting a promoted
narrative candidate to come from the same filing as the table candidate it would displace is the
most direct fix for the exact failure mode HELDOUT-009 demonstrates, and is a natural next experiment,
not implemented here (out of this spec's scope — see `specs/002-metadata-based-retrieval/spec.md`).

## `us_sec_10k_filing`: first evaluation cycle (2026-12-30) — approved

Until now this class had no evaluation at all — no parser comparison, no chunking comparison, no
manifest approval (Report 1/5 both flagged it as "not safe to onboard yet"). This run gives it one,
following the same methodology as `mdna_extract`'s original Phase 1–4 work, for the 4 filings in this
class: ARCA Biopharma, Atreca, Trinity Place Holdings, and Wheeler REIT (full US SEC Form 10-Ks, 91–198
pages each — much longer than `mdna_extract`'s pre-extracted MD&A page ranges).

### Parser comparison

Docling and pdfplumber were run on 7 representative pages across all 4 filings — the exact pages the
golden dataset's 11 answerable questions for this class cite (ARCA p.52/53, Atreca p.83/86, Trinity
p.49/50, Wheeler p.29; Wheeler's own p.25–26 pair was already covered in the original Phase 1
exploration, `PARSER_FINDINGS.md`).

**Result: decisive, in the opposite direction from `mdna_extract`.** pdfplumber's `extract_tables()`
returned **zero detected tables** on 3 of the 4 filings' representative pages (ARCA, Atreca, Trinity) —
every page collapsed into a single undifferentiated paragraph block, headers and figures run together
with no column structure at all. Docling cleanly separated heading / table (with real cell structure) /
trailing-note blocks on every page tested. Only on Wheeler did pdfplumber extract any table structure,
and even there it merged two distinct tables' columns in a way Docling did not. **Docling is the parser
for this class** — unlike `mdna_extract`, where `pdfplumber`'s coarser extraction measurably won on
retrieval despite Docling's better table fidelity (Report 2). This filing shape evidently doesn't
trigger whatever document/encoding quirk made pdfplumber competitive for `mdna_extract`.

### Chunking-strategy comparison

All 4 filings were parsed once with Docling, then chunked 3 ways (`structure_aware`, `recursive`,
`parent_child`, all at 400 tokens, enrichment disabled) into 3 isolated experimental namespaces
(`exp_us_sec_docling_<strategy>`, deleted after scoring), each scored against the golden dataset's 11
answerable questions for this class (document_class_filter restricted to these 4 filenames; FOLIO-025's
second citation, to Armadale Capital — a different, unapproved class — isn't in any of these
namespaces, so that comparison half can't be scored here; it shows as a miss in every run for that
reason, not because of this class's own chunking).

| Chunking strategy | Hit Rate@3 (strict) | Evidence completeness (strict) |
|---|---|---|
| `structure_aware`, 400 tok | 54.5% | 50.0% |
| `recursive`, 400 tok | 63.6% | 42.9% |
| `parent_child`, 400 tok | **63.6%** | **71.4%** |

`parent_child` ties `recursive` on Hit Rate@3 but with meaningfully better evidence completeness — the
coarser parent-level retrieval unit suits a full 10-K's longer, more deeply nested sections (a parent
section containing several related tables/paragraphs) better than a single flat chunk size does. This
mirrors why `parent_child` was tried for `mdna_extract` at all (Report 2), just with the opposite
outcome: there it broke structural coherence (run #5); here, with a longer, more hierarchically
structured document, it's the best of the three.

### Enrichment check

One more variable, holding `parent_child`/Docling/400 tokens fixed: does `enrichment_enabled=True`
help? (Metadata-only — `enrich_chunks()` adds company/section/table-title fields to each record's
metadata; it never touches `original_text` or the embedded text, per `contextualize_for_embedding`'s
own docstring and `mdna_extract`'s FR-002 precedent.)

**Result: no difference at all** — identical 63.6% Hit Rate@3, identical 71.4% evidence completeness,
identical per-question hit/miss pattern to the unenriched run. Expected: `mode="fixed"` search never
reads the enrichment metadata fields, so turning them on can't change which records rank in the top-3.
**Enrichment is left disabled** — same as `mdna_extract`, and with zero measured benefit here there's no
reason to carry the extra metadata.

### A real bug found along the way: `chunk_parent_child()` never actually bounded parent chunks

Moving this comparison's winning config (`parent_child`) into production surfaced a pre-existing bug:
`chunk_parent_child()` correctly packed each section's units into `parent_max_tokens`-sized groups, then
immediately flattened all those groups back into *one* before building the parent chunk — silently
undoing the split regardless of `parent_max_tokens`, so every top-level section became exactly one
unbounded parent chunk. This never surfaced for `mdna_extract` (small, pre-extracted sections never grew
large enough to matter) but a full 10-K's longest section did: Atreca's production ingest failed with
`Metadata size is 43079 bytes, which exceeds the limit of 40960 bytes per vector` — a single oversized
parent chunk. Fixed in `src/folio/chunk.py` to build one parent chunk per `_pack()` group instead of
flattening them, with a regression test (`tests/test_chunks.py`) asserting a section larger than
`parent_max_tokens` splits into several bounded parents. **Re-ran this section's whole comparison with
the fix** before trusting it: the numbers below are unchanged byte-for-byte (63.6% / 71.4%, identical
per-question hit/miss pattern, for both the unenriched and enriched `parent_child` runs) — the bug
changed chunk boundaries but none of the 11 questions' actual top-3 results, so the comparison's verdict
stands. Production was ingested with the fixed code (`folio ingest`, after clearing the stale
buggy-chunked records from both Pinecone and the real run history).

### Decision: approved

`config/manifest.json`'s `us_sec_10k_filing` entry: `parser: docling`, `chunking_strategy: parent_child`,
`max_tokens: 400`, `enrichment_enabled: false`, pointing to this section. 63.6% Hit Rate@3 / 71.4%
evidence completeness is comparable to — and on evidence completeness, better than —
`mdna_extract`'s own golden-set numbers (66.7% / 50.0%) that justified its approval.

**Honest gaps, not hidden**: this rests on 11 golden-dataset questions only — no held-out check exists
for this class yet (the 20-question held-out set was built specifically for `mdna_extract`, T033/FR-022,
after its own golden-set approval). The same pattern should be followed here before this class is
trusted as deeply as `mdna_extract` is. FOLIO-025 (the ARCA/Armadale comparison question) can't be
scored meaningfully until `uk_annual_report_accounts` also has an approved config — it's a real miss in
every run above for that reason alone, not a chunking failure.

### Held-out check (same day, same pattern as T033) — a real, much larger gap than `mdna_extract`'s

16 new questions, written from real figures in the 4 filings' actual PDF text, on pages none of the 11
golden questions cite (`Questions/Folio_Held_Out_Dataset.csv`, `HELDOUT-US-001`–`016`) — 4 per filing,
same density as `mdna_extract`'s held-out set. Run for real against the production index
(`us_sec_10k_filing_v1`, the approved `parent_child` config, after the `chunk_parent_child` fix above).

| Metric | Golden set (promoted) | Held-out, 16 questions |
|---|---|---|
| Hit Rate@3 (strict) | 63.6% | **31.2%** |
| Evidence completeness (strict) | 71.4% | 60.0%* |
| Source accuracy | 63.6% | 31.2% |

\* Computed over strict hits only (5 of 16), same caveat as `mdna_extract`'s own held-out check — not
directly comparable to the golden set's denominator.

**This gap (32.4 points) is more than double `mdna_extract`'s own held-out gap (11.7 points), and the
mechanism is the same failure mode, just more severe.** 11 of 16 misses are `search_wrong_page`.
Spot-checking with `folio search` (HELDOUT-US-001, HELDOUT-US-013) shows: a specific footnote detail
("$42.4 million of cash equivalents consisting of money market funds," buried in Note 3 on p.59; "$3.07
million other nonrecurring expenses... $2.61 million in loan defeasance payments," in an FFO
reconciliation on p.30) loses to a generic, headline financial-statement table (the Balance Sheet, the
Statement of Operations) that shares vocabulary with the question but doesn't contain the actual figure.
**Why this is worse here than for `mdna_extract`**: the golden set's own 11 questions mostly ask about
headline financial-statement line items (balance sheet, income statement, cash-flow totals) — exactly
what a generic summary table is good at winning. A full 10-K has far more pages of notes than
`mdna_extract`'s pre-extracted MD&A sections, so there are more competing generic tables and more
distance between a buried footnote fact and the summary tables that outrank it. This is the same
narrative/footnote-vs-table competition `002-metadata-based-retrieval` targeted for `mdna_extract` (and
didn't solve, see that spec's write-up above) — it's not a new problem, but it's a bigger instance of it.

**What this does and doesn't mean for the approval above**: it does not reverse the decision on its own
— `us_sec_10k_filing` was approved on the golden set's real, pre-registered 63.6%, and that number hasn't
changed. But a gap this large (31.2% vs. 63.6%, worse than a coin flip on buried facts) is a materially
bigger signal than `mdna_extract`'s own held-out check gave, and "63.6% Hit Rate@3" should not be read as
describing how this class performs on deep-footnote questions — only on the kind of headline-figure
question the golden set happens to ask. Whether this is still an acceptable trade for approval, or
whether it should move back to `needs_review`-style caution pending a fix (the same `chunk_type`-boosting
idea, or deeper per-section chunking) is flagged here as a decision, not resolved unilaterally.

## Ninth run (003-narrative-boost-constrained, 2026-12-31): a same-filing constraint on the boost — a clean fix for `mdna_extract`, a different failure mode surfaces for `us_sec_10k_filing`

`002-metadata-based-retrieval`'s own write-up named the direct fix for its HELDOUT-009 regression —
BCB Bancorp's correct table chunk was displaced by a *different filing's* (CSG Systems) narrative
chunk — as a future attempt, out of that spec's scope: restrict a promoted narrative candidate to
come from the same filing as the table candidate it would displace. This run implements exactly
that (`specs/003-narrative-boost-constrained/`): `PineconeStore.search(mode="narrative_boosted")`
now compares two candidates using the existing `BOOST_MARGIN` boost only when they share the same
`filename`; across a filing boundary, raw unboosted scores decide the order, always. No other code
changed — `chunk_type` metadata already existed for both classes before this run started (see note
below), and no re-ingestion was needed or performed.

### A data-integrity finding, found and resolved before trusting any number below

Before running this experiment's own baseline, a direct, read-only check against the real
`us_sec_10k_filing_v1` Pinecone namespace found its **golden-set baseline (`mode="fixed"`, this
feature's own code untouched) measures 72.7% Hit Rate@3 today, not the 63.6% this file's own
"first evaluation cycle" section above recorded.** Investigated by hand before accepting either
number: the held-out baseline reproduces exactly (31.2%, same 11 misses, same 60.0% evidence
completeness as recorded) — ruling out general nondeterminism in the search/scoring pipeline — and
`artifacts/run_history.db` shows each of the 4 filings ingested exactly once, under manifest
version `0.2.0`, with no retries. The most likely explanation: 63.6% was recorded from the
**isolated experimental namespace** (`exp_us_sec_docling_parent_child`, deleted after scoring, per
this project's own convention) during the chunking comparison, and this file's claim that the
post-bugfix "re-ran this section's whole comparison... unchanged byte-for-byte" check was itself
only re-verified inside that same now-deleted sandbox namespace — not against the real production
index after its own final ingestion. Docling's parsing step has documented OCR nondeterminism that
could plausibly shift one borderline chunk boundary between two separately-run parses without
moving held-out's more clearly-wrong misses. This was surfaced to the person running this
experiment, who decided: use the real, measured **72.7%** as the honest current baseline for this
experiment (not 63.6%), and record this discrepancy here rather than resolve it unilaterally —
it predates this feature and is a separate, open question about `us_sec_10k_filing`'s approval
record, not something this run's own comparator change caused or should paper over.

### `mdna_extract` — real improvement, no regression, promoted

| Metric | Golden (fixed) | Golden (constrained boost) | Held-out (fixed) | Held-out (constrained boost) |
|---|---|---|---|---|
| Hit Rate@3 (strict) | 66.7% (unchanged) | 66.7% (unchanged) | 55.0% (9 misses) | **60.0% (8 misses)** |
| Evidence completeness | 50.0% | 50.0% | 100.0%* | 100.0%* |
| Source accuracy | 66.7% | 66.7% | 55.0% | 60.0% |

\* Same caveat as every prior held-out check in this file — strict hits only, not directly
comparable to the golden set's denominator.

**HELDOUT-004 (CSG Systems's 2022 capex, the question `002`'s own boost fixed) is a hit again**,
and **HELDOUT-009 (BCB Bancorp's income tax provision, the question `002`'s unconstrained boost
broke) is confirmed still a hit** — directly inspected, not just inferred from the aggregate: under
`fixed`, BCB's own table chunk (p.4-5) is the top result; under the constrained boost, it still is,
because CSG Systems's narrative chunk is no longer eligible to be compared against it at all (a
different `filename`). On the previously-identified miss subset (the 4 golden misses + 9 held-out
misses this file's own prior runs tag — 13 questions): 0/13 (0%) under `fixed`, 1/13 (7.7%) under
the constrained boost — the exact same subset-level number `002` measured for its *unconstrained*
boost, but this time **with zero new regressions on the full set** (the held-out miss list under
the constrained boost is precisely the baseline's 9 misses minus HELDOUT-004 — no new question
appears). Both spec.md SC-003 (subset improves) and SC-004 (no full-set regression) hold.

**Recommendation: promote.** This is the clean result `002` was looking for and didn't get —
genuinely the same mechanism, correctly scoped to stop at a filing boundary. The same-filing
constrained `narrative_boosted` mode is now `mdna_extract`'s recommended retrieval mode. This run
does not change `config/manifest.json`'s schema or `mdna_extract`'s entry — no field there records
a retrieval mode today, and every caller (`folio search`, `folio trace`, `folio evaluate`) already
chooses `fixed` vs `narrative_boosted` explicitly per call, never implicitly from the manifest —
wiring this recommendation into an actual default call path (so a caller gets it without passing
`--retrieval-mode` explicitly) is a separate, small piece of work this run intentionally did not
do (`specs/003-narrative-boost-constrained/research.md` Unknown 5), and is flagged here for a
follow-up spec if a literal default is wanted.

### `us_sec_10k_filing` — a real win on the targeted bug, but a *different* regression — not promoted

| Metric | Golden (fixed) | Golden (constrained boost) | Held-out (fixed) | Held-out (constrained boost) |
|---|---|---|---|---|
| Hit Rate@3 (strict) | 72.7%\*\* | 72.7% (unchanged) | 31.2% (11 misses) | 37.5% (10 misses) |
| Evidence completeness | 75.0% | 75.0% | 60.0%* | 83.3%* |
| Source accuracy | 72.7% | 72.7% | 31.2% | 37.5% |

\* Strict hits only, same caveat as above. \*\* The real, current production baseline — see the
data-integrity finding above, not the 63.6% recorded in this file's earlier section.

**Both of the questions this file's earlier section spot-checked are now hits**, directly
confirmed: HELDOUT-US-001 is a different question type (a specific footnote figure with no
same-filing narrative candidate close enough to be boosted at all — unaffected either way, still a
miss) — HELDOUT-US-013 (Wheeler REIT's $3.07M non-recurring expenses, p.30) is fixed: its own page
is now promoted ahead of the two generic tables (p.25, p.38) that previously beat it, same filing.
HELDOUT-US-009 (Trinity Place Holdings' $275.8M NOL carryforward, p.52) is fixed the same way.

**But a previously-correct question broke: HELDOUT-US-003** (ARCA Biopharma's $96,000 401(k)
matching contribution, p.64) **regressed from a hit to a miss.** Directly inspected: under `fixed`,
the correct page-64 table chunk is the 3rd-ranked result (score 0.5433); under the constrained
boost, a *same-filing* narrative chunk from page 51 — topically unrelated to the 401(k) question,
not a competing-but-wrong table, just irrelevant — scores close enough to a different table
candidate to get boosted ahead of it, and that promotion pushes the real page-64 answer out of the
returned top-3 window entirely. **This is not the cross-filing bug this run's comparator targets
and fixes** — the candidates here are all from the same filing, exactly the case the constraint is
designed to leave untouched — **it is a different instance of the same root weakness `002`'s own
write-up already named**: "the boost rule... has no way to tell that the narrative candidate is
irrelevant to the question's actual subject, only that its raw similarity score happened to land
close enough." The same-filing constraint narrows *where* that weakness can bite (never across a
filing boundary); it does not, and was never scoped to, fix the weakness itself.

On the previously-identified miss subset (3 golden misses — FOLIO-011, FOLIO-021, FOLIO-025,
measured against the honest 72.7% baseline above, not the stale 63.6% figure — plus 11 held-out
misses, 14 questions total): 0/14 (0%) under `fixed`, 2/14 (14.3%) under the constrained boost
(HELDOUT-US-009 and HELDOUT-US-013). Taken alone, this subset number looks like a clear win and
would pass an SC-003-style bar. **It is exactly the trap `002`'s own write-up warned against**:
"a win on a previously-missed question traded for a new loss on a previously-correct one," with
the flat aggregate (31.2% → 37.5%) again concealing it, the same way `002`'s unchanged 9/20 did.
spec.md SC-004 (no full-set regression) does not hold for this class.

**Recommendation: do not promote**, independent of `mdna_extract`'s promotion above (spec.md User
Story 3) — `us_sec_10k_filing` keeps `mode="fixed"` as its only production-recommended mode.
`config/manifest.json`'s `us_sec_10k_filing` entry is left unchanged. The same-filing constraint
itself stays in the codebase, tested, available as an explicit opt-in — the natural next fix for
*this* class's own regression is the same "tell a relevant narrative candidate from an irrelevant
one" problem `002` already flagged as unsolved, now confirmed to bite within one filing's own
candidates too, not only across filings — not attempted here (out of this run's scope).
