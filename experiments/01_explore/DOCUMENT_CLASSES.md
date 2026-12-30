# Document class exploration — tasks.md T018, spec.md FR-001/FR-003/FR-004

Inspected page 1 of all 10 supplied filings (`artifacts/raw_pdfs/`) to find a **content-based**
classification scheme — never filename-based (FR-003), even though the filenames here happen to hint
at the same split.

## First attempt — and the false positive it produced

The first candidate signal was a plain substring check over each filing's first 10 pages:
`"form 10-k"` and `"securities and exchange commission"` anywhere in that text, intended to separate
full SEC 10-K filings from the five pre-extracted "Financial Research Extract" page ranges.

This matched every real 10-K correctly, but also matched **Weis Markets' extract** — a false positive.
Its own MD&A text reads:

> "...the Financial Statements included in the Quarterly Reports on Form 10-Q and the Annual Report
> on Form 10-K filed with the U.S. Securities and Exchange Commission..."

A completely ordinary cross-reference inside the body text, not a cover page — triggering both
substrings incidentally. This is the exact failure mode the project exists to catch: a classifier that
looks right until a particular filing's own prose happens to contain the words it's hunting for.

## What actually separates the three classes

Checking **only page 1** (not pages 1-10 — a running header/TOC entry can repeat "Item 7" on nearly
every early page regardless of class) for the literal two-line SEC cover-page phrase, newline included:

```
"united states\nsecurities and exchange commission"
```

This string only appears as the literal opening lines of a real SEC cover page — never as natural
prose elsewhere (unlike "securities and exchange commission" alone, which recurs constantly in
footnotes and disclosures). Checked against all 10 filings' actual page-1 text, with no false positive
this time:

| Filing | Class |
|---|---|
| ARCA Biopharma | `us_sec_10k_filing` |
| Atreca | `us_sec_10k_filing` |
| Trinity Place Holdings | `us_sec_10k_filing` |
| Wheeler REIT | `us_sec_10k_filing` |
| Armadale Capital | `uk_annual_report_accounts` |
| BCB Bancorp | `mdna_extract` |
| CSG Systems International | `mdna_extract` |
| Incyte | `mdna_extract` |
| Medallion Financial | `mdna_extract` |
| Weis Markets | `mdna_extract` |

## The three classes

1. **`us_sec_10k_filing`** — a full US SEC Form 10-K, cover page and all. Signal: page 1 contains
   `"united states\nsecurities and exchange commission"`.
2. **`uk_annual_report_accounts`** — a UK-style annual report/accounts (AIM-listed company, no SEC
   cover page). Signal: page 1 contains `"annual report and accounts"`. **n=1 in the supplied set
   (Armadale Capital)** — not enough filings to run a fair parser/chunking experiment yet
   (Constitution Principle on fair pre-registered experiments); flagged, not silently approved.
3. **`mdna_extract`** — a pre-extracted page range starting directly inside a filing's
   Item 5/6/7 Management's Discussion & Analysis section, with no cover page at all. Deliberately
   matched by a **dedicated positive signal set** (`"item 5."`, `"item 6."`, `"item 7."` and their
   no-space variants, `"issuer repurchases of equity securities"`,
   `"management's discussion and analysis"`) rather than "whichever filing matched neither other
   class" — classification-by-elimination would silently misclassify any future 11th filing of a
   genuinely new, unanticipated shape as this class instead of routing it to `needs_review`.
   Checked against all 10 filings' real page-1 text: every `mdna_extract` filing matches at least one
   signal, and none of the other 5 filings match any of them — no cross-class ambiguity.

## What this does *not* decide yet

These are classification-only findings. **No parser or chunking strategy is approved for any of these
three classes** — `experiments/02_parse/PARSER_FINDINGS.md`'s findings only cover two individual pages
(one from `mdna_extract`'s Medallion Financial, one from `us_sec_10k_filing`'s Wheeler REIT), not a
fair, class-wide comparison. `config/manifest.json` marks all three classes `"status": "draft"` for
exactly this reason — until each has its own evaluation (tasks.md T024/T029), the pipeline will
correctly refuse to ingest any filing under them (`ManifestNotApprovedError`).
