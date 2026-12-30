# Report 2: Parsing and Chunking Experiment Report

**Covers**: spec.md §9 Deliverables ("Parsing and chunking experiment report"), tasks.md T021–T032/T035.
Source material: [`experiments/02_parse/PARSER_FINDINGS.md`](../experiments/02_parse/PARSER_FINDINGS.md),
[`experiments/04_evaluate/EVALUATION_FINDINGS.md`](../experiments/04_evaluate/EVALUATION_FINDINGS.md),
[`src/folio/chunk.py`](../src/folio/chunk.py), [`src/folio/parse_pages.py`](../src/folio/parse_pages.py).

This report has two parts: **which parser** to use (Docling vs. pdfplumber), and **which chunking
strategy** to use, each backed by real, reproducible experiments rather than assumed.

---

## Part 1: Parser comparison

### Method

Two parsers — Docling and pdfplumber — were run on the same 3 real pages from 2 supplied filings,
chosen because they contain financial tables with the specific structural risks the client brief
calls out (reversed/misattributed year columns, footnotes displaced from the figures they qualify).
Both parsers run **locally** — no filing is ever sent to a hosted/third-party service. All extracted
text/table values in the findings are copied verbatim from actual tool output, never invented or
estimated.

**Pages tested**: Medallion Financial source page 7 (a "90+ days past due" table, 3 year-columns,
footnote markers), and Wheeler REIT source pages 25–26 (two separate comparison tables back to back).

### What a parser must get right, and what it must not do

| Check | Docling | pdfplumber |
|---|---|---|
| Prose reading order, correct word spacing | **Pass** | **Fail** on Medallion (see below) |
| Table cell numeric values match source exactly | Pass on both pages | Pass on both pages |
| Table header stays attached to its data rows | Pass on both pages | Pass on Medallion, **fail** on Wheeler p26 |
| Footnote markers legible and associated with their table | Pass — rendered as readable lines | Partial — present in cells but not rendered as readable text |

### The two real, reproducible pdfplumber failures found

**Word-merging (document-specific, not universal).** On Medallion's PDF encoding, pdfplumber's
output runs words together: `"Forthe"`, `"yearended"`, `"December31,2022"`, and table row labels like
`'Homeimprovement'` and `'Totalloans90daysormorepastdue'`. A row-label match against "Home
improvement" would silently fail on this extraction. Docling's output on the identical page has
normal spacing throughout. The same pdfplumber code produced clean, correctly spaced text on the
Wheeler filing — so this is a per-document risk tied to how that PDF's font/encoding exposes
word-break information, not a blanket pdfplumber defect.

**Silently dropping a table's header row (page-dependent, not universal).** pdfplumber's
`extract_tables()` output for Wheeler page 26 has **no header row at all** — the grid starts
directly at the first data row, so the table's numbers have no visible year/column identity without
separately finding and re-attaching the prose heading above it. This is a direct instance of the
client brief's own incident pattern ("Operating margin 14.2% 17.6%" — the reader couldn't tell which
year was which). pdfplumber correctly kept the header on Medallion page 7 — so this is page/layout
dependent, not a blanket defect either. Docling correctly reconstructed the header on both pages.

**One fix verified to generalize (FR-006's requirement):** Docling's page-isolated table
reconstruction — the mechanism that correctly preserves Wheeler page 26's header — was confirmed
working on Medallion page 7's unrelated table as well, not just the page it was first noticed on.

### Recommendation from this pass

**Docling is the default parser candidate**: zero failures across every positive and negative test
case in this sample. pdfplumber was kept in the comparison rather than discarded, per FR-007's
framing — "which parser suits which layout," not a single universal winner.

### What the full 10-filing evaluation (`EVALUATION_FINDINGS.md`) later showed

The provisional "Docling by default" recommendation above was explicitly flagged as needing the full
10-filing sweep before being locked in — and when `mdna_extract`'s full evaluation cycle actually ran
(8 experiments, 5 filings), the parser swap was tried directly (run #6): **pdfplumber, not Docling,
produced the best real Hit Rate@3 for this class** (66.7% vs. Docling's 50.0%), at the cost of lower
evidence completeness (50.0% vs. 66.7%).

This is a genuine, principled trade-off, not a contradiction of Part 1's findings — and the mechanism
is explainable directly from Part 1's own evidence:

- Docling's *cleaner, more uniform* table extraction (the strength documented above) means many
  different tables in the same filing share near-identical boilerplate structure (e.g.
  `"Percentage Change | 2022 vs. 2021 | ... | %"`), which makes their embeddings hard to tell apart —
  the root cause traced across `mdna_extract`'s evaluation runs.
- pdfplumber's messier, less-structured extraction (34 blocks vs. Docling's 325 on the same Weis
  Markets filing) reads more like continuous narrative, with less repeated tabular boilerplate across
  different tables — making each chunk's embedding more textually distinct, at the real cost of a
  correctly-retrieved chunk being less likely to carry the clean, exact figure the question needs.

**Neither parser is "wrong."** Docling remains the better *extraction-fidelity* choice (Part 1's own
conclusion stands), and is the right default for any class where retrieval precision isn't the
bottleneck. For `mdna_extract` specifically — a class dense in near-duplicate financial tables —
pdfplumber's coarser extraction turned out to help retrieval more than Docling's fidelity helped
evidence completeness, which is exactly why `config/manifest.json` sets `mdna_extract`'s parser to
`pdfplumber`, not Docling.

---

## Part 2: Chunking strategy comparison

### The four strategies implemented (`src/folio/chunk.py`)

| Strategy | Description |
|---|---|
| `recursive` | Fixed-size baseline — packs atomic content units up to `max_tokens`, no section awareness |
| `structure_aware` | Closes a chunk at every heading-path change as well as the size budget, so a section's own content stays together |
| `parent_child` | One coarse ~2000-token "parent" chunk per top-level heading section, plus fine-grained ~400-token "children" tagged with their parent's id — both embedded and upserted |
| `structure_aware_context` | Same as `structure_aware`, except each table unit's own text is prepended with up to 2 narrative sentences immediately preceding it under the same heading |

All four share one invariant (FR-012a, enforced by a shared greedy packer): a chunk boundary never
splits an atomic unit — a table, a sentence, a figure label — and never leaves a heading-only unit
dangling without its content. This is verified by `tests/test_chunks.py`'s context-preservation suite
(26 test cases across all four strategies and FR-015a's six boundary scenarios: table continuing
across a page break, repeated table headers across row groups, a long bullet near the size limit, a
heading immediately followed by a table, a footnote on a different page than its figures, and a
mid-sentence size cutoff).

### Real experiment results for `mdna_extract` (5 filings, 16 of 30 golden questions cite this class)

Eight real, pre-registered-methodology experiments were run, every one honestly reported whether it
helped or hurt — nothing below is a hypothesis stated without being tested:

| # | Configuration | Hit Rate@3 (strict) | Evidence completeness (strict) |
|---|---|---|---|
| 1 | `structure_aware`, 400 tok, Docling (original baseline) | 50.0% | 66.7% |
| 2 | `structure_aware`, 800 tok, Docling | **41.7%** (worse) | 60.0% (worse) |
| 3 | `structure_aware`, 400 tok + contextualized embedding, Docling | **33.3%** (worse, widest margin) | — |
| 4 | `structure_aware`, 250 tok, Docling | 41.7% (worse) | 60.0% (worse) |
| 5 | `parent_child`, Docling | 41.7% (worse) | 40.0% (worse) |
| 6 | `structure_aware`, 400 tok, **pdfplumber** | **66.7%** (best) | 50.0% |
| 7 | `structure_aware_context` (hybrid), 400 tok, Docling | 41.7% (worse) | — |
| 8 | `structure_aware`, 400 tok, pdfplumber, **recursive + unenriched** | 66.7% (tie with #6) | 50.0% (tie with #6) |

### What was tried, and why each one failed to beat the baseline

- **Bigger chunks (run #2, 800 tokens)**: hypothesis was that more context would help disambiguate
  near-duplicate tables. Result: worse on both metrics. Doubling chunk size merges more of the
  filing's dense, similarly-worded financial tables into a single chunk, blending several tables'
  vocabulary into one embedding rather than sharpening the distinction.
- **Smaller chunks (run #4, 250 tokens)**: tried in the other direction. Also worse — smaller chunks
  don't carry enough surrounding context to disambiguate a table either. 400 tokens is a local
  optimum, not a monotonic "smaller/bigger is better" result in either direction. (This run also
  surfaced and fixed a real production bug: `store.py`'s `read_back()` passed every chunk id in a
  Pinecone URL rather than the request body, which hit a 414 error once chunking got fine enough —
  292 chunks for one filing. Fixed with batched fetch calls, `MAX_FETCH_BATCH`, and its own regression
  test — not just worked around for this experiment.)
- **Embedding-text enrichment (run #3)**: prepending `Company:`/`Section:`/`Table:`/`Period:` headers
  to the embedded text, on the theory that explicit identity would separate near-duplicate tables.
  Worst result of all eight runs: many chunks of the same filing share *identical, verbose*
  `section_path`/`table_title` strings, so the prepended header added shared boilerplate rather than
  distinguishing text — making chunks textually *more* alike, the opposite of the intent.
  `contextualize_for_embedding()` is kept in `enrich.py`, tested, but unused in production as a result.
- **`parent_child` (run #5)**: a structural, not a tuning, failure. Every newly-missed question's
  top-3 results were parent-level chunks — none of the fine-grained children the strategy is designed
  to retrieve ever surfaced. Under plain cosine similarity with no retrieval-time distinction between
  parent and child hits (FR-017's fixed top-3, no-filters methodology), a parent's broader text
  systematically out-scores its children, defeating the strategy's own intended benefit. This is a
  methodology-level incompatibility, not a config to retune — `parent_child` needs a search step that
  knows to prefer children, which FR-017 doesn't provide.
- **`structure_aware_context` hybrid (run #7)**: purpose-built to combine Docling's table fidelity
  with narrative context, targeting the exact root cause traced in runs #1 and #6. Still worse: the
  same generic narrative sentence (e.g. a standard "year-over-year comparisons are the primary
  calculations..." intro) often precedes *several different tables* in the same filing, so prepending
  it added shared, non-distinguishing text rather than something unique to each table.

### What worked, and the trade-off it carries

**`structure_aware` + `pdfplumber` + `max_tokens=400` (run #6)** is the single best result across all
eight experiments — the only configuration clearing SC-002's revised targets (Hit Rate@3 ≥ 65%,
evidence completeness ≥ 50%). It comes at the cost documented in Part 1: pdfplumber's coarser table
extraction means a correctly-retrieved chunk is less likely to carry the clean, exact figure the
question needs, versus Docling.

**Enrichment is an exact tie with the unenriched baseline (run #8)**, down to identical per-question
results and identical record counts. Investigated rather than assumed a coincidence:
`score.py`'s evidence-completeness check only ever reads a chunk's own `original_text` for numeric
tokens — it never references any enrichment field, and enrichment can't feed retrieval either (FR-017
forbids using it as a search filter, and `contextualize_for_embedding` was tried and reverted in
run #3). Enrichment isn't harmful; it currently has no path to measurably help either metric. This is
why `mdna_extract` ships with `enrichment_enabled=false` — see Report 1 for the full decision record.

### What was ruled out as out-of-scope, not avoided

One idea — decomposing a cross-document comparison question into one query per cited filing — was
examined and explicitly ruled **out of scope**: it would require filtering the search call per-file,
directly conflicting with FR-017's fixed "no filters, no reranking" methodology, decided before any
run was performed. The one comparison-category question in the golden set (FOLIO-024) is an accepted,
named limitation of that fixed methodology, not a bug patched around within this evaluation.

### Final state

| Configuration | Hit Rate@3 (strict) | Evidence completeness (strict) |
|---|---|---|
| `structure_aware`, 250 tok, Docling | 41.7% | 60.0% |
| `structure_aware`, 400 tok, Docling (original baseline) | 50.0% | 66.7% |
| `structure_aware`, 800 tok, Docling | 41.7% | 60.0% |
| `structure_aware`, 400 tok + contextualized embedding, Docling | 33.3% | — |
| `parent_child`, Docling | 41.7% | 40.0% |
| **`structure_aware`, 400 tok, pdfplumber (approved)** | **66.7%** | **50.0%** |
| `structure_aware_context` (hybrid), 400 tok, Docling | 41.7% | — |
| `structure_aware`, 400 tok, pdfplumber, unenriched | 66.7% (tie) | 50.0% (tie) |

**Approved for `mdna_extract`**: `pdfplumber` parser, `structure_aware` chunking, `max_tokens=400`,
enrichment disabled (`config/manifest.json` version `0.2.0`). `us_sec_10k_filing` and
`uk_annual_report_accounts` have no evaluation runs yet and remain `draft` — this report's findings do
not transfer automatically to either class, since the parser trade-off above is specific to
`mdna_extract`'s particular density of near-duplicate financial tables.
