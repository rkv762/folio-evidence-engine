# Folio Evidence Engine

[![GitHub](https://img.shields.io/badge/GitHub-rkv762%2Ffolio--evidence--engine-181717?logo=github)](https://github.com/rkv762/folio-evidence-engine)
[![CI](https://github.com/rkv762/folio-evidence-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/rkv762/folio-evidence-engine/actions/workflows/ci.yml)
[![Architecture diagram](https://gitdiagram.com/diagram-badge.svg)](https://gitdiagram.com/rkv762/folio-evidence-engine?utm_source=readme&utm_medium=badge)

[![Architecture diagram of rkv762/folio-evidence-engine](https://gitdiagram.com/rkv762/folio-evidence-engine/diagram.png)](https://gitdiagram.com/rkv762/folio-evidence-engine?utm_source=readme&utm_medium=picture)

*(Project name for "Project Folio" — the client brief's internal codename — kept as the feature/branch name
throughout the spec-driven docs below.)*

An evidence-traceable search pipeline for Marrow Street Research's morning research desk: turns incoming
equity-research PDFs into searchable, source-traceable records in Pinecone, so an analyst can ask a
question, read a few passages in context, and open the exact source page to verify a claim before it goes
into an investment note.

> **Honest status, up front.** The pipeline is implemented and tested (153 tests), with two document
> classes (`mdna_extract`, `us_sec_10k_filing`) approved for production, each backed by two real
> evaluation rounds (golden + held-out). `us_sec_10k_filing`'s held-out check shows a real, material gap
> — **72.7%** Hit Rate@3 on the golden set (the real, current production number — a stale **63.6%** was
> recorded earlier from a since-deleted experimental namespace, corrected 2026-12-31, see
> `EVALUATION_FINDINGS.md`'s ninth run) vs. **31.2%** on 16 held-out questions, worse than `mdna_extract`'s
> own gap and reported for the same reason: see
> [`EVALUATION_FINDINGS.md`](experiments/04_evaluate/EVALUATION_FINDINGS.md). The hosted
> evaluation UI is **deployed and live** — see [Evaluation access](#evaluation-access) for the URL and
> the seeded evaluator login. Operations and Engineering read a Postgres mirror of run history, kept
> current by a small sync job (`folio sync`, T051) — run it after an `ingest`/`retry` and those two
> views show exactly what `folio status` shows locally. Everything the hosted UI shows also works from
> the CLI — see [Run it on your laptop](#run-it-on-your-laptop).

## What it does

- **Classifies** every incoming filing by its actual content — never its filename — into a document
  class (`mdna_extract`, `us_sec_10k_filing`, `uk_annual_report_accounts`), routing anything that matches
  zero or multiple classes to `needs_review` instead of guessing.
- **Parses** each filing with whichever of two real parsers (Docling, pdfplumber) was proven to suit that
  class, by real comparison on real pages — not a single "best" parser picked once and assumed to
  generalize.
- **Chunks** context-safely: a chunk boundary is never allowed to separate a figure from the heading, unit,
  or period that gives it meaning — checked against six concrete scenarios (page-spanning tables,
  shared-header row groups, long bullets, orphaned headings, far-away footnotes, mid-sentence cuts),
  across all four chunking strategies, every time.
- **Embeds and upserts** to Pinecone idempotently — reprocessing a filing never creates duplicate records,
  and a failed run retries safely (regression-tested, not just assumed).
- **Evaluates** every candidate configuration against a 30-question golden dataset *and* a 20-question
  held-out set before anything is promoted to production — with the losing configurations, and the
  honest gap between golden-set and held-out performance, documented rather than hidden.
- **Traces** every answer back to its exact source document, page, and section — the opposite of "a
  chatbot that answers questions about filings," which is the easy, unsafe version of this problem.

**Why this matters**: financial PDFs routinely separate a figure from the context that makes it
meaningful — a table's column headings on one page, its data rows on the next; a unit disclosure
(`"$'000"`, `"unaudited"`) in a footnote far from the number it qualifies. The client brief's own trigger
story is concrete: an analyst misread a reversed-year table (`"Operating margin 14.2% 17.6%"`) because the
column headings that would have disambiguated it sat on a different page. A context-blind retrieval
system makes this worse, not better — it returns a plausible-looking passage that's actually wrong.

## How it works

```mermaid
flowchart LR
    A[PDF dropped in inbox/] --> B[classify.py\ncontent-signal rule]
    B -->|exactly one match| C[parse_pages.py\nDocling or pdfplumber]
    B -->|zero or multiple matches| X[needs_review]
    C --> D[chunk.py\n4 context-safe strategies]
    D --> E[enrich.py\ncompany/period/unit/section]
    E --> F[store.py\nembed + upsert to Pinecone]
    F --> G{config/manifest.json\napproved?}
    G -->|yes| H[production namespace]
    G -->|no| Y[refused: ManifestNotApprovedError]
    H --> I[evaluate.py\ngolden + held-out scoring]
    I --> J[search / trace CLI\nand hosted UI]
```

Nothing is promoted from `draft` to `approved` in the manifest without a real, recorded experiment
pointing back to it (`experiments/`) — this is enforced by the loader itself
(`ManifestMissingProofError`), not just a convention.

### How each document class is parsed

| Document class | Parser | Chunking strategy | Why (real comparison, not a default) |
|---|---|---|---|
| `mdna_extract` | pdfplumber | structure-aware, 400 tokens, enrichment off | 8 real experiments compared parser × strategy × token-size × enrichment combinations; this configuration cleared both revised SC-002 targets ([Report 2](reports/2_parsing_and_chunking_report.md)) |
| `us_sec_10k_filing` | Docling | parent-child, 400 tokens, enrichment off | Docling vs. pdfplumber on 7 representative pages (pdfplumber detected zero tables on 3 of 4 filings); 3 chunking strategies compared for real — `parent_child` won on both Hit Rate@3 (63.6% at comparison time, see correction below) and evidence completeness (71.4%); enrichment measured no effect. Held-out check (16 questions): **31.2%** — a real, larger-than-`mdna_extract`'s gap, same failure mode ([`EVALUATION_FINDINGS.md`](experiments/04_evaluate/EVALUATION_FINDINGS.md#us_sec_10k_filing-first-evaluation-cycle-2026-12-30--approved)). **Correction (2026-12-31)**: the real production golden-set number measures **72.7%**, not 63.6% — the original figure came from a since-deleted experimental namespace that was never re-verified against production after final ingestion; see `EVALUATION_FINDINGS.md`'s ninth run. |
| `uk_annual_report_accounts` | — | — | Only one supplied filing in this class — too thin to evaluate meaningfully yet |

Docling and pdfplumber are genuinely compared, not one declared a universal winner: on the same BCB
Bancorp table, Docling preserves year-column headers and footnote markers as readable text while
pdfplumber drops the header row and merges adjacent words — yet the *approved* `mdna_extract` config uses
pdfplumber anyway, because the measured end-to-end retrieval trade-off favors it for this class's specific
density of near-duplicate financial tables ([Report 2](reports/2_parsing_and_chunking_report.md),
[Report 5](reports/5_decision_memo.md)).

### Hosted evaluation console (deployed and live — see [Evaluation access](#evaluation-access))

Four views, each gated behind Supabase Auth (`web/`, Next.js):

| View | What it shows |
|---|---|
| **Operations** | Per-filing ingestion outcomes (`completed`/`skipped`/`needs_review`/`failed`), with the reason for each |
| **Research** | Ask a question, see top-3 results with citation (file/page/section), compare chunking strategies side by side |
| **Review** | Trace any record back to its original text, enrichment metadata, and (once wired) source page image |
| **Engineering** | Failed runs with root cause, plus a deliberate-failure fixture for demoing a bad-result investigation on cue |

The hosted UI is read-only by design: `folio ingest` never runs from a serverless function (Docling is
too heavy for Vercel's limits) — it runs from the CLI, and the UI mirrors results via Supabase. See
[Report 4](reports/4_operating_guide.md)'s "Deployment architecture" section for the full reasoning.

## Run it on your laptop

No deployed instance exists yet, but every capability the hosted UI would expose already works from the
CLI (FR-037 requires this):

```bash
# 1. Install
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"

# 2. Configure credentials (your own Pinecone project — see "Setting up credentials" below)
cp .env.example .env   # then edit .env with your own real values

# 3. Drop filings into inbox/ and ingest
folio ingest                 # classify, parse, chunk, enrich, embed, upsert, verify
folio ingest --dry-run       # see the plan without writing anything

# 4. Ask questions, same as the hosted Research view
folio search "What was the loan loss provision in 2022?" --class mdna_extract

# 5. Trace a result back to its source, same as the hosted Review view
folio trace <record-id> --class mdna_extract

# 6. Check per-file status, same as the hosted Operations view
folio status

# 7. Re-run the real evaluation yourself
folio evaluate              # golden dataset — 66.7% Hit Rate@3 for mdna_extract
folio evaluate --held-out   # held-out, 20 questions never seen by the golden set — 55.0%

# 7a. The same-filing-constrained boost recommended for mdna_extract (opt-in, not the default)
folio evaluate --held-out --retrieval-mode narrative_boosted   # 60.0% — see below
```

Full command reference, including what each outcome means and what Research Operations should never do:
[Report 4 — Operating Guide](reports/4_operating_guide.md).

## Results

| Metric | Golden set (30 questions, 12 answerable for `mdna_extract`) | Held-out set (20 questions, written after approval) |
|---|---|---|
| Hit Rate@3 (strict) | 66.7% | **55.0%** |
| Source accuracy | 66.7% | 55.0% |
| Evidence completeness (strict) | 50.0% | 100.0%\* |

\* Computed over only 11 hits, not directly comparable at this sample size — see
[`EVALUATION_FINDINGS.md`](experiments/04_evaluate/EVALUATION_FINDINGS.md) for the caveat in full.

**The held-out number is reported because it matters, not because it's flattering.** It's a real,
material gap below the golden-set figure that justified approval, run for real against the same
production Pinecone index, and it holds steady whether scored on the first 8 held-out questions or the
full 20. Every one of the 9 held-out misses traces to the same cause: an MD&A narrative sentence stating
a figure loses retrieval to a financial-statement table from the same filing that shares vocabulary with
the question. This is named as an open problem, not smoothed over —
[Report 5](reports/5_decision_memo.md) treats ~55%, not 66.7%, as the honest current estimate.
`mode="fixed"` is still every production path's only default — see below for the opt-in,
recommended-but-not-yet-wired-as-default improvement to 60.0%.

153 tests pass, including a regression test that proves a failed-then-retried ingestion produces no
duplicate or orphaned records, one that proves re-ingesting an unchanged filing keeps skipping no
matter how many times in a row it's repeated (see the idempotency fix note below), and a
context-preservation suite that runs all six FR-015a scenarios against all four chunking strategies
(24 checks, all passing).

**Idempotency fix (2026-12-30)**: a repeat ingest of an already-processed filing correctly produced
`skipped` — but that `skipped` outcome then became the *latest* record for the file, and the
completed-run check only recognized `"completed"` as already-done. So a *third* ingest of the same
unchanged file saw `"skipped"` as latest, decided the file wasn't done after all, and fully
reprocessed it (re-classified, re-parsed, re-embedded, re-upserted) before skipping correctly again on
the fourth. Not a correctness bug — chunk/record IDs are deterministic, so no duplicates ever landed
in Pinecone and SC-004 held throughout — but a real, silent inefficiency: a skip could itself set up
unnecessary work on the very next run. Found while re-capturing the demo video's idempotency CLI
frame, and fixed in `src/folio/pipeline.py`: the check now also accepts a prior `"skipped"` outcome,
with the document class carried forward from that prior run so the manifest version on a skip record
is actually recorded (it silently wasn't before, which would have reintroduced the same break).

**Narrative-vs-table retrieval experiment (2026-12-30, not promoted)**: the held-out gap's root cause
(above) was addressed as its own pre-registered experiment, per Constitution Principle IX —
[spec](specs/002-metadata-based-retrieval/spec.md), full write-up in
[`EVALUATION_FINDINGS.md`](experiments/04_evaluate/EVALUATION_FINDINGS.md#eighth-run-002-metadata-based-retrieval-2026-12-30-metadata-based-narrative-boosting--mixed-net-zero-not-promoted).
A new `chunk_type` metadata signal and an opt-in boosted search mode fixed one held-out miss but broke a
previously-correct question in the same run (a different filing's narrative chunk, close enough in
score, displaced the right table chunk) — net zero on the aggregate rate, but not a safe trade.
**Not promoted**: `mdna_extract`'s production retrieval is unchanged (`mode="fixed"`, the only mode any
production path uses); the new mode stays in the codebase, tested, for a future fix that constrains the
boost to the same filing as the candidate it would displace.

**Same-filing-constrained boost (2026-12-31)**: that exact fix —
[spec](specs/003-narrative-boost-constrained/spec.md), full write-up in
[`EVALUATION_FINDINGS.md`](experiments/04_evaluate/EVALUATION_FINDINGS.md#ninth-run-003-narrative-boost-constrained-2026-12-31-a-same-filing-constraint-on-the-boost--a-clean-fix-for-mdna_extract-a-different-failure-mode-surfaces-for-us_sec_10k_filing).
`narrative_boosted` now only boosts a candidate against another from the *same filing* — for
`mdna_extract`, this is a clean win: held-out rises to **60.0%** (8 misses, down from 9) with zero
new regressions, directly confirmed on both the question `002` fixed and the one it broke.
**Recommended for `mdna_extract`**, though not yet wired as the literal production default (no
manifest field reads it today — a caller still opts in with `--retrieval-mode narrative_boosted`).
For `us_sec_10k_filing`, the same change fixes its own two spot-checked held-out misses but breaks
a *different*, previously-correct question — a same-filing but topically-irrelevant narrative chunk
displaced the right answer, the same root weakness `002` named, just not the cross-filing instance
this fix targets. **Not promoted for `us_sec_10k_filing`** — the two classes' outcomes are
independent, exactly as `003`'s own spec required.

**Also found and corrected while running this check**: `us_sec_10k_filing`'s golden-set baseline
measures **72.7%** against real production, not the 63.6% this file recorded at approval time — see
the "data-integrity finding" in `EVALUATION_FINDINGS.md`'s ninth run for the full investigation. The
held-out number (31.2%) was unaffected and reproduces exactly.

## Project completion

All 76 of 76 tasks in [`tasks.md`](specs/001-folio-evidence-pipeline/tasks.md) are complete, including
every one that initially looked blocked on external accounts, files or a human:

- Pipeline implemented, tested, and evaluated twice (golden + held-out).
- `mdna_extract` approved with a real backing experiment; two classes correctly remain `draft`.
- Hosted UI built against all four views, deployed, and live, with a real seeded evaluator login.
- Reports 1–6 written from real data, no fabricated numbers — including a demo video assembled from
  real CLI output and real screenshots of the live deployment (Report 6), and a real 11th filing
  (First Keystone Corporation's actual FY2024 10-K, outside the 10 originally supplied) run through
  the unmodified pipeline to validate SC-006 (Report 1 §5).
- CI (tests + lint + build) green on every push.
- The Operations/Engineering sync job (`folio sync`, T051) — Supabase's mirrored run history is real,
  pushed from the real local runs, and confirmed live in both views.

## Built with

- **Pipeline**: Python 3.11, Docling + pdfplumber, Pinecone (`llama-text-embed-v2`, 1024-dim), Typer CLI, pytest + ruff
- **Hosted UI**: Next.js 16, React 19, Supabase (Auth + Postgres), shadcn/ui + Tailwind
- **Process**: GitHub Spec Kit (spec → plan → tasks, approved before any code), a versioned manifest gate, and real experiments as the only path from `draft` to `approved`

## Status

| Artifact | State |
|---|---|
| Constitution | [`.specify/memory/constitution.md`](.specify/memory/constitution.md) — v1.1.0, ratified |
| Spec | [`specs/001-folio-evidence-pipeline/spec.md`](specs/001-folio-evidence-pipeline/spec.md) — Approved |
| Plan (HLD/LLD/architecture) | [`specs/001-folio-evidence-pipeline/plan.md`](specs/001-folio-evidence-pipeline/plan.md) — Approved |
| Tasks | [`specs/001-folio-evidence-pipeline/tasks.md`](specs/001-folio-evidence-pipeline/tasks.md) — **76 of 76 complete** |
| Pipeline (`src/folio/`) | **Implemented** — classify, parse (Docling + pdfplumber), chunk (4 strategies), enrich, embed/upsert, evaluate, CLI (`ingest`/`retry`/`status`/`search`/`trace`/`evaluate`/`sync`). 153 tests passing |
| Manifest (`config/manifest.json`) | 2 of 3 document classes **approved** for production (`mdna_extract`, `us_sec_10k_filing`); `uk_annual_report_accounts` remains `draft` — see Report 1 and [`EVALUATION_FINDINGS.md`](experiments/04_evaluate/EVALUATION_FINDINGS.md) |
| Reports | [`reports/`](reports/) — classification/configuration, parsing/chunking, retrieval evaluation, operating-guide/decision-memo, and demo-script deliverables all written (Reports 1–6) |
| Hosted evaluation UI (`web/`) | **Deployed and live** — see [Evaluation access](#evaluation-access). Research/Review query the real production Pinecone index; Operations/Engineering show real run history, kept current by `folio sync` (T051) |
| Demo video | **Recorded** — real CLI output + real screenshots of the live hosted UI, assembled into an MP4; see [Report 6](reports/6_demo_script.md) for exactly what it shows. Stored outside the repo (`demo/`, git-ignored) per tasks.md T069 |

**What "2 of 3 classes approved" means in practice**: the pipeline will correctly *refuse* to ingest
a filing under `uk_annual_report_accounts` today (`ManifestNotApprovedError`) — this is by design, not
a bug, until it has its own real evaluation cycle (currently only one supplied filing, too thin to
compare parsers/chunking strategies fairly). `us_sec_10k_filing` was approved 2026-12-30 after its own
real evaluation cycle — see [`EVALUATION_FINDINGS.md`](experiments/04_evaluate/EVALUATION_FINDINGS.md).
See [`reports/5_decision_memo.md`](reports/5_decision_memo.md) for the original recommendation on what
was safe to onboard first versus what needed more work (written before this class's evaluation ran).

## What's here

- `Folio_Client_Brief (1).pdf`, `Folio_Engagement_Pack_Updated.pdf` — the source client materials this
  project is built from.
- `Questions/` — the 30-question golden dataset, the 20-question held-out set, and the student question
  list, used to score every parsing/chunking/enrichment configuration before it's approved for production.
- `data/Folio_Equity_Research_10_PDFs.zip` — the 10 supplied filings for Phase 1 (text + tables, no
  images yet).
- `src/folio/` — the pipeline itself: classification, parsing, chunking, enrichment, the Pinecone store
  wrapper, evaluation/scoring, and the `folio` CLI. `tests/` holds its 150-test suite.
- `config/manifest.json`, `config/class_signals.json` — the versioned registry of which document
  classes are approved for production, with which parser/chunking configuration, and the content
  signals used to recognize each class.
- `experiments/` — the real, recorded experiments behind every parser/chunking/enrichment decision in
  the manifest — nothing is promoted to production without a pointer back to one of these.
- `reports/` — the five written deliverables: classification & configuration, parsing & chunking,
  retrieval evaluation, the day-to-day operating guide, and the decision memo.
- `web/` — the hosted evaluation UI (Next.js + Supabase + Pinecone), deployed and live (see
  [Evaluation access](#evaluation-access)).
- `specs/001-folio-evidence-pipeline/` — the spec, plan, and tasks for this feature.
- `AI-GOVERNANCE.md`, `SECURITY.md` — quick-reference governance and security rules; the full rules live
  in the constitution.

## Evaluation access

**Live URL**: **https://folio-evidence-engine.vercel.app**

**Evaluator login** (seeded specifically for grading, via Supabase Auth):

| Field | Value |
|---|---|
| Email | `evaluator@folio-evidence-engine.demo` |
| Password | `99rl0M5UPZs887xo!1` |

This login is documented here deliberately — it gates a non-production, read-mostly demo of public
company-filing data, not a production system (spec.md FR-038). It is **not** an infrastructure secret
(see below), and is rotated/disabled once evaluation is complete.

### Quick test — sample questions and a Record ID

Only **`mdna_extract`** is approved for production search (see [Report 1](reports/1_classification_and_configuration.md)
for why the other two classes aren't) — pick it from **Research**'s dropdown, then try any of these
real questions. Each was actually run against the live index while writing this README, so the result
you get back should look like this:

| Question | Filing it answers from | Top result you should see |
|---|---|---|
| What was the loan loss provision in 2022? | Medallion Financial | The allowance-for-loan-losses roll-forward table (p.36 or p.6) |
| What was BCB Bancorp's net interest income in 2022? | BCB Bancorp | The 2022-vs-2021 net interest income table (p.9–11) |
| What was CSG Systems International's total revenue in 2022? | CSG Systems International | Consolidated statements of income (p.20) |
| How many retail stores did Weis Markets operate in 2022? | Weis Markets | "Weis Markets is a conventional supermarket chain that operates 197 retail stores..." (p.1) |

For **Review**, use document class `mdna_extract` and this real, verified Record ID:

```
00cf8bf7c4cba1d11d9b42b531f94a1c209c866e3da1e7eab55df27fd346bd9b
```

It traces to Medallion Financial's consolidated balance sheet (p.23) — the exact same record the
loan-loss-provision question above can surface. Any Record ID shown in a **Research** result also
works in **Review**; this one is just here so you don't have to search first to get one.

**Try a question the data can't answer, too** — e.g. swap "2022" for a year that isn't in these
filings (2026, say). You'll still get 3 results back, not an empty state or an error: search always
returns its closest semantic matches, even when none of them actually answer what was asked (FR-017's
fixed top-3, no-filters methodology — there's no separate check that the retrieved text contains the
literal answer). That's by design, not a bug: reading the citation and judging whether it actually
answers the question is the analyst's job, which is exactly what the filename/page/score next to each
result, and **Review**'s full source trace, are for.

Beyond these, **Operations** shows real per-file ingestion outcomes (completed/skipped/needs_review/
failed, with reasons) and **Engineering** shows real failed runs — both read a Postgres mirror of the
pipeline's local run history, kept current by `folio sync` (tasks.md T051).

**Every capability the hosted UI exposes also works from the CLI** — see
[Run it on your laptop](#run-it-on-your-laptop) above and
[`reports/4_operating_guide.md`](reports/4_operating_guide.md) for full command usage.

## Setting up credentials (infrastructure secrets)

**Never put a real infrastructure API key or secret** (Pinecone, Supabase service-role key, etc.) **in
this README, in any spec/plan file, or in any other committed file.** This project follows Constitution
Principle V (Credential & Secret Hygiene): infrastructure credentials only ever live in environment
variables — this is a different thing from the evaluator login above.

```bash
cp .env.example .env            # pipeline (Pinecone)
cp web/.env.local.example web/.env.local   # hosted UI (Supabase)
```

Then edit `.env` / `web/.env.local` with your own real values — both are listed in `.gitignore` and are
never committed. The `.example` files (which *are* committed) list only the variable **names** the
project needs, with no values. On Vercel/Supabase, the same variable names are set in each platform's own
environment-variable settings, never in the repo.

## Working on this project

This project is developed spec-first:

1. Read the constitution, spec, and plan before writing any code.
2. No application code, test, migration, or infrastructure change is written for a feature until its
   spec and plan have been explicitly approved. This feature's spec and plan are approved, and
   implementation has followed `tasks.md` task by task since.
3. Work happens on a feature branch; nothing is pushed or merged to `main` without the project owner's
   go-ahead.
4. A document class only moves from `draft` to `approved` in `config/manifest.json` when a real,
   recorded experiment justifies it (Constitution Principle IX) — this applies for the life of the
   project, not just during initial build-out.

See the constitution's "Governance" and "Development Workflow & Quality Gates" sections for the full
rules, and the plan's "Credentials" section for how secrets are handled.
