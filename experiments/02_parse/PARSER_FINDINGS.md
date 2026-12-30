# Parser Comparison — Findings (Pass 1)

**Scope**: A first, representative pass per spec.md FR-005–FR-007/FR-011 and tasks.md T021–T025 — not yet
the full 10-filing sweep. Two parsers (Docling, pdfplumber) were run on the same 3 real pages from 2
supplied filings, chosen because they contain financial tables with the specific structural risks the
client brief calls out (reversed/misattributed year columns, footnotes displaced from the figures they
qualify). All extracted text/table values below are copied verbatim from actual tool output — nothing is
invented or estimated.

**Environment**: `.venv` (Python 3.11), `docling` + `pdfplumber` + `pypdfium2` + `pikepdf`, run locally
(no filing sent to any hosted/third-party service — Constitution Principle "Secrets & Data Handling").

**Pages tested**:
1. `Medallion_Financial_..._pages_37-55_and_67-101.pdf`, source page 7 — a "90+ days past due" table with
   3 year-columns (2022/2021/2020) and footnote markers `(1)`/`(*)`, plus two further tables on the same
   page (loan-collateral-in-process-of-foreclosure, 2022 and 2021).
2. `Wheeler_REIT_Annual_Report.pdf`, source pages 25–26 — a results-of-operations comparison table
   (page 25) followed, on page 26, by a *separate* interest-expense breakdown table with its own
   "December 31, 2022 / 2021 / Change / % Change" header row.

---

## Positive test cases (what a parser MUST get right)

| ID | Case | Docling | pdfplumber |
|----|------|---------|------------|
| PT1 | Prose reading order with correct word spacing | **Pass** — "The following table shows the trend in loans 90 days or more past due..." | **Fail** on Medallion — see NT1 |
| PT2 | Table cell numeric values match source exactly | **Pass** on both pages | **Pass** on both pages (values themselves are intact even when labels are corrupted) |
| PT3 | A table's column-identity header stays attached to its data rows | **Pass** on both pages | **Pass on Medallion p7, FAIL on Wheeler p26** — see NT2 |
| PT4 | Footnote markers legible and still associated with the table they qualify | **Pass** — `(1)` and `(*)` rendered as readable footnote lines directly under the Medallion table | **Partial** — markers are present in cell values (`'*'`, `'(1)'`-style tokens) but not rendered as readable footnote text; a downstream reader has to reconstruct them from raw cells |

## Negative test cases (failure modes a parser must NOT exhibit)

**NT1 — Must NOT merge words together, corrupting text tokens.**
Real pdfplumber output on Medallion page 4 (prose) and page 7 (table row labels):
```
"For the year ended December31, 2022, our net loans receivable yielded 11.77%..."
         ^^^ "Forthe" / "yearended" / "December31,2022" are run together elsewhere in the same paragraph
```
Table row labels from the same page, verbatim from `extract_tables()`:
```
'Homeimprovement'
'Totalloans90daysormorepastdue'
'Loancollateralinprocessofforeclosure–December31,2021'
```
**Verdict: pdfplumber FAILS this case on Medallion's PDF encoding.** The numeric cell values are intact,
but every text label is word-merged — a row-label match against "Home improvement" (the segment name used
elsewhere in the filing) would silently fail on this extraction. Docling's output on the identical page
has normal spacing throughout ("Home improvement", "Total loans 90 days or more past due"). This is a
real, reproducible, document-specific failure — the same pdfplumber code produced clean, correctly spaced
text on the Wheeler filing (see PT1 row), so it is not a universal pdfplumber defect, but a per-document
risk tied to how that PDF's font/encoding exposes word-break information. **This is exactly the kind of
case FR-007 ("suits which kind of page layout, not a universal best parser") anticipates.**

**NT2 — Must NOT silently drop a table's column-identity header.**
Real `pdfplumber.extract_tables()` output for Wheeler page 26, in full (not truncated):
```
['Property debt interest - excluding Cedar debt', '$', '14,717', '', '$', '14,611', '', '$', '106', '', '0.73', '%']
['Convertible Notes interest (1)', '3,739', None, '', '1,610', None, '', '2,129', None, '', '132.24', '%']
... (5 more data rows) ...
['Total Interest Expense', '$', '30,107', '', '$', '33,028', '', '$', '(2,921)', '', '(8.84)', '%']
```
**There is no header row at all** — the grid starts directly at the first data row. The table's own
heading ("Interest Expense") and its column header ("December 31, 2022 | December 31, 2021 | Change |
% Change") exist on the page but were not captured as part of the table. Read in isolation, this table's
numbers have **no visible year/column identity** — a human or an LLM given only this extracted table could
not tell which column is 2022 and which is 2021 without separately finding and correctly re-attaching the
prose heading above it. **This is a direct, real instance of the client brief's own incident pattern**
("Operating margin 14.2% 17.6%" — the reader could not tell which year was which). Docling's conversion of
the same page correctly reconstructs the header: `| December 31, - 2022 | December 31, - 2021 | Changes -
Change | Changes - % Change |`.

**NT3 — Must NOT misattribute a value to the wrong year/column.**
Checked by reconciling pdfplumber's Medallion table-0 output against the source page text manually: values
line up correctly under their year when the (None-padded) header row is read alongside the data rows —
e.g. `'Recreation', ..., '$','7,365', ..., '0.4','%', ..., '$','3,818', ..., '0.3','%', ...` does match
2022→$7,365/0.4% and 2021→$3,818/0.3% against the source. **No misattribution found in this sample** on
either parser for the Medallion table — but note this required *manually* re-pairing a ragged,
`None`-padded row against a 3-level header row to verify; an automated chunker naively reading pdfplumber's
raw cell grid, without that reconciliation step, is exactly where a future misattribution bug would hide.
This is a concrete design requirement for `chunk.py`/`enrich.py` (FR-012a), not just a parser finding.

**NT4 — Must NOT merge two logically distinct tables into one blob.**
Both parsers kept Medallion page 7's three tables (90-days-past-due; 2022 foreclosure-collateral;
2021 foreclosure-collateral) separate, and kept Wheeler's page-25 and page-26 tables separate (confirmed:
page 26's table is a genuinely distinct table — "Interest Expense" breakdown — not a continuation of
page 25's operations-comparison table, despite being on the very next page; see note below). **No merge
failure found on either parser in this sample.**

---

## Which parser is doing well, and where

**Docling is clearly the stronger parser on every page tested here**: correct word spacing, correct table
structure, headers preserved with their data, footnotes rendered as readable text. On this evidence it is
the leading candidate as the **default parser**.

**pdfplumber's documented failure modes in this sample** are specific and reproducible, not vague:
1. Word-merging in prose/labels, on at least one filing's PDF encoding (Medallion) — not reproduced on
   Wheeler, so this looks document/encoding-dependent rather than universal.
2. Silently dropping a table's header row on at least one page (Wheeler p26) while correctly keeping it on
   another page of the same document (Medallion p7) — so this is also page/layout-dependent, not a blanket
   pdfplumber defect.

This matches FR-007's framing exactly: the question isn't "which parser is best" but "which parser suits
which layout" — and on this sample, pdfplumber's failure modes are triggered by specific per-page/per-font
conditions that a classification or validation rule could in principle detect (e.g., a cheap post-parse
check: "does extracted text contain a run of >N characters with no whitespace?" would have caught NT1;
"does every detected table have a header row distinct from its first data row?" would have caught NT2).

**Caveat on generalization (FR-006)**: this is 3 pages across 2 filings. Before locking in "Docling
by default" as the production manifest's choice, this needs to run against the full 10-filing set
(tasks.md T024) to confirm the pdfplumber failures recur (or don't) on more pages, and to check Docling's
own failure modes don't appear elsewhere (it has not failed on any case tested so far, but 3 pages is not
enough to conclude it never does — e.g., its layout model could still mis-order a genuinely complex
multi-column page, which these 3 pages didn't test). The next pass should specifically add: a page with
side-by-side (not stacked) multi-column text, a scanned/low-quality page if one exists, and the actual
table-continuation-across-pages case (none of the pages above turned out to be a true continuation — see
note below) to exercise FR-010/FR-011's carry-forward rule.

**Correction to initial hypothesis**: Wheeler pages 25→26 were initially suspected to be one table
spanning a page break (a key scenario for FR-010/FR-011 and the chunking context-preservation requirement,
FR-012a/FR-015a). Docling's page-isolated conversion revealed this is **not** a continuation — page 26
opens with its own distinct heading ("Interest Expense") and its own table, unrelated to page 25's table.
A genuine page-spanning table (same table, headers only on the first page) still needs to be found in the
full 10-filing sweep for FR-010/FR-011 and the context-preservation test suite (tasks.md T026a scenario 1)
to have a real example to validate against, rather than a synthetic/fabricated one.

## Recommendation (provisional, pending the full 10-filing sweep)

- **Default parser candidate: Docling.** Zero failures on this sample across both positive and negative
  test cases; preserves structure, spacing, and footnote association better than pdfplumber everywhere
  tested.
- **Keep pdfplumber in the comparison, not discard it** — per FR-007, the goal is "which parser suits
  which layout," not a single winner; pdfplumber may still be faster/cheaper and sufficient for simpler,
  prose-only pages, which this sample did not isolate for a speed/cost comparison (FR-007's "processing
  time and cost" axis is still open — not measured in this pass).
- **Action before approving any manifest entry**: run both parsers across the full 10-filing set (not just
  3 pages), add automated post-parse checks for the two reproducible pdfplumber failure signatures above
  (word-run-without-whitespace; table-with-no-header-row), and specifically hunt for a real page-spanning
  table to validate the continuation rule against.
