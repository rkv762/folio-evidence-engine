# Report 1: Classification and Configuration

**Covers**: spec.md §9 Deliverables, tasks.md T018/T019/T034. Source material:
[`experiments/01_explore/DOCUMENT_CLASSES.md`](../experiments/01_explore/DOCUMENT_CLASSES.md),
[`config/class_signals.json`](../config/class_signals.json), [`src/folio/classify.py`](../src/folio/classify.py),
[`config/manifest.json`](../config/manifest.json).

## 1. How filings are classified

Classification is **content-based, never filename-based** (FR-003): `classify_document()` in
`src/folio/classify.py` lower-cases a filing's extracted text and checks it against each document
class's list of plain substrings (`config/class_signals.json`). A class matches if **any** of its
signals appears anywhere in the text.

The rule is deliberately strict about ambiguity (Constitution Principle VIII):

- **Exactly one** matching class → classified.
- **Zero** matching classes → `needs_review`, reason: "No document class's signals matched this
  filing's content."
- **More than one** matching class → `needs_review`, reason names every class matched — never
  silently defaulted to "whichever looks closest."

This means an 11th filing of a genuinely new shape is routed to a human, not misclassified, by
design (SC-006's promise).

## 2. The three classes, and how each signal was chosen

Inspecting page 1 of all 10 supplied filings (not pages 1-10 — a running header or table-of-contents
entry can repeat text like "Item 7" on nearly every early page regardless of class) surfaced three
classes:

| Class | Signal(s) used | Why |
|---|---|---|
| `us_sec_10k_filing` | `"united states\nsecurities and exchange commission"` (literal two-line cover-page phrase, newline included) | A full US SEC Form 10-K, cover page and all |
| `uk_annual_report_accounts` | `"annual report and accounts"` | A UK-style annual report/accounts (AIM-listed, no SEC cover page) |
| `mdna_extract` | `"item 5."`, `"item 6."`, `"item 7."` (and no-space variants), `"issuer repurchases of equity securities"`, `"management's discussion and analysis"` | A pre-extracted page range starting directly inside Item 5/6/7 MD&A, no cover page at all |

### A false positive the first attempt produced

The first candidate signal for `us_sec_10k_filing` was a plain substring check for `"form 10-k"` and
`"securities and exchange commission"` **anywhere** in the first 10 pages. It matched every real
10-K correctly — but also matched **Weis Markets' `mdna_extract`**, whose own MD&A text reads:

> "...the Financial Statements included in the Quarterly Reports on Form 10-Q and the Annual Report
> on Form 10-K filed with the U.S. Securities and Exchange Commission..."

An ordinary cross-reference inside the body text, not a cover page — triggering both substrings
incidentally. This is exactly the failure mode the project exists to catch: a classifier that looks
right until a particular filing's own prose happens to contain the words it's hunting for.

**The fix**: narrow the check to the literal two-line opening phrase of a real SEC cover page, and
check only page 1, not an arbitrary early range. Re-verified against all 10 filings with no false
positive.

### Why `mdna_extract` uses a dedicated positive signal set, not elimination

`mdna_extract` is matched by its own signals, not "whichever filing matched neither other class."
Classification-by-elimination would silently misclassify any future filing of a genuinely new,
unanticipated shape as this class instead of correctly routing it to `needs_review` — the project's
own stated failure mode to avoid.

## 3. Classification result for all 10 supplied filings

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

No cross-class ambiguity in the supplied set: every `mdna_extract` filing matches at least one of
its signals, and none of the other 5 filings match any of them.

## 4. Current manifest configuration (`config/manifest.json`, version `0.2.0`)

| Class | Status | Parser | Chunking strategy | `max_tokens` | Enrichment | Justifying experiment |
|---|---|---|---|---|---|---|
| `mdna_extract` | **approved** | `pdfplumber` | `structure_aware` | 400 | disabled | [`experiments/04_evaluate/EVALUATION_FINDINGS.md`](../experiments/04_evaluate/EVALUATION_FINDINGS.md) |
| `us_sec_10k_filing` | draft | — | — | — | — | none yet |
| `uk_annual_report_accounts` | draft | — | — | — | — | none yet |

`Manifest.load()` (`src/folio/manifest.py`) enforces that an `approved` entry **must** carry a
`justifying_experiment` pointer (`ManifestMissingProofError` otherwise), and `approved_entry()` is
the *only* way production code (`pipeline.py`) reads a class's config — a `draft` class's config
raises `ManifestNotApprovedError` rather than silently falling back to a default. This was verified
directly: `Manifest.load("config/manifest.json").approved_entry("us_sec_10k_filing")` and the same
call for `uk_annual_report_accounts` both correctly raise; only `mdna_extract` resolves.

### Why only `mdna_extract` is approved

`mdna_extract` is the only class with a real, pre-registered evaluation cycle behind it — eight
separate experiments varying chunk size, chunking strategy, embedding-text enrichment, and parser,
all honestly reported whether they helped or hurt (see Report 2 and `EVALUATION_FINDINGS.md` for the
full trace). `us_sec_10k_filing` and `uk_annual_report_accounts` have **no evaluation runs at all**
yet — `uk_annual_report_accounts` additionally has only one supplied filing (Armadale Capital),
which is not enough to run a fair comparison in the first place (flagged in
`DOCUMENT_CLASSES.md`, not silently approved anyway). Promoting either without a real backing
experiment would violate Constitution Principle IX.

### The `mdna_extract` approval decision

After eight real experiments (full trace in `EVALUATION_FINDINGS.md`), the best configuration found —
`pdfplumber` parser, `structure_aware` chunking, `max_tokens=400` — clears SC-002's revised targets
(Hit Rate@3 ≥ 65% strict-page, evidence completeness ≥ 50% strict-page) but exactly ties the
unenriched fixed-size baseline on every measured metric. Per the user's explicit decision
(2026-12-30), this class ships with **enrichment disabled**: since enrichment provides no measured
retrieval or scoring benefit under FR-017's fixed search methodology, there's no reason to pay its
processing cost. This is an accepted trade-off, not an oversight — the `search` CLI's human-readable
unit/period/section display is a casualty of it for this class specifically, and remains available to
re-enable if a future change lets enrichment metadata actually feed retrieval or scoring (option (a) in
`EVALUATION_FINDINGS.md`, not pursued here).

## 5. Generalization check: an 11th filing outside the supplied 10 (tasks.md T047, SC-006)

A real, publicly filed 10-K not among the 10 supplied filings — **First Keystone Corporation**'s
FY2024 Form 10-K (CIK 0000737875, filed with the SEC 2025-03-26; `artifacts/raw_pdfs/
First_Keystone_Corporation_Annual_Report.pdf`, 130 pages, sourced from AnnualReports.com, a public
repository of company annual reports) — was run through the unmodified pipeline (`folio ingest`, no
code change) specifically to test SC-006, which the spec deliberately writes to accept either
outcome: *"either correctly classified and processed, or routed to review with a clear, specific
reason."*

**Result**: `needs_review — No document class's signals matched this filing's content.` This is the
second SC-006 branch, and it is explainable, not mysterious — tracing it down:

- `us_sec_10k_filing`'s only content signal is the literal phrase
  `"united states\nsecurities and exchange commission"` (`config/class_signals.json`) — it requires a
  line break between "united states" and "securities and exchange commission".
- First Keystone's cover page genuinely contains this SEC-boilerplate phrase — but `pdfplumber`
  extracts it as `"UNITED STATES SECURITIES AND EXCHANGE COMMISSION"` on a single line (a space, not
  a newline), because of how this particular filing's PDF was laid out/converted. The signal's
  newline requirement doesn't match a semantically identical phrase that happens to wrap differently.

**This is a real, newly-discovered brittleness in the signal set, not a pipeline bug** — the
classifier didn't crash, didn't hang, and didn't force a wrong match; it correctly declined to guess
and routed to `needs_review` with the exact reason, exactly as designed (Report 1 §1). The brittleness
is that a single-line-vs-wrapped difference in otherwise-identical boilerplate, driven by the source
PDF's own layout rather than by anything about the filing's *actual class*, can flip the outcome. None
of the original 10 filings' cover pages happened to extract with this exact line break, so this gap
was invisible until a genuinely new filing was tried — which is the entire point of T047/SC-006.

**Deliberately not fixed here.** T047 specifies "no code change required," and this project's spec-
first governance (see `README.md`'s "Working on this project") requires a spec/plan update and
explicit approval before changing classification logic, even for a one-line signal tweak. Recorded as
a known, named limitation for a future `class_signals.json` revision — e.g., matching on
whitespace-normalized text, or an regex allowing any whitespace run between the two phrase halves —
rather than quietly patched to make this specific test pass.
