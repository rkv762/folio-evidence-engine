# Folio Evidence Engine

[![GitHub](https://img.shields.io/badge/GitHub-rkv762%2Ffolio--evidence--engine-181717?logo=github)](https://github.com/rkv762/folio-evidence-engine)
[![CI](https://github.com/rkv762/folio-evidence-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/rkv762/folio-evidence-engine/actions/workflows/ci.yml)

*(Project name for "Project Folio" — the client brief's internal codename — kept as the feature/branch name
throughout the spec-driven docs below.)*

An internal evidence-search pipeline for Marrow Street Research's morning research desk: turns incoming
equity-research PDFs into searchable, source-traceable records in Pinecone, so an analyst can ask a
question, read a few passages in context, and open the exact source page to verify a claim before it goes
into an investment note.

The pipeline is implemented and tested; one document class (`mdna_extract`) is approved for production
use, backed by a real, recorded experiment. See [Status](#status) below for exactly what's built, what's
still draft, and what's deliberately not done yet.

## Problem statement — what we're solving

Marrow Street Research's analysts manually dig through dozens of equity-research PDFs every morning to
verify numbers before they go into a client note. That's slow, and worse, it's error-prone in a specific
way: financial PDFs often separate a figure from the context that makes it meaningful — a table's column
headings on one page, its data rows on the next; a unit disclosure ("$'000", "unaudited") in a footnote
far from the number it qualifies; a heading that silently changes what a later table means. The client
brief's own trigger story makes the stakes concrete: an analyst misread a reversed-year table ("Operating
margin 14.2% 17.6%") because the column headings that would have disambiguated it were on a different
page. A context-blind retrieval system makes this worse, not better — it can return a plausible-looking
passage that's actually wrong.

We're **not** building "a chatbot that answers questions about filings" — that's the easy, unsafe version.
We're building a system where every answer is **traceable to its exact source** (document, page, section)
and where the pipeline itself is **evidence-based rather than defaults-based**: no parser or chunking
strategy is used in production until it has proven itself against real pages from these filings and a
30-question golden dataset, with the losing alternatives documented, not hidden. Three specific failure
modes we design against:

1. **Silent context loss** — a chunk boundary that separates a number from the heading/unit/period that
   gives it meaning (a hard requirement — see spec.md FR-012a — with six concrete test scenarios).
2. **False confidence** — the system must say when it doesn't know, and must never "prove" an answer the
   corpus doesn't actually support (the golden dataset's unanswerable questions exist specifically to
   catch this).
3. **Unrepeatable or unsafe operations** — reprocessing a filing must never create duplicate records, a
   failed run must retry safely, and nothing is promoted to production without a recorded experiment
   justifying it.

**The approach, concretely**: classify each filing by content (not filename) → compare ≥2 parsers
(Docling, pdfplumber) and ≥3 chunking strategies per class, each checked for context preservation → score
every candidate against the golden dataset with dual strict/accepted-page scoring → only promote an
"approved" configuration into a versioned manifest that the production pipeline reads → expose the whole
thing, plus a hosted evaluation UI (Vercel + Supabase), so a reviewer can inspect *why* a configuration was
chosen, not just trust that it was.

## Status

| Artifact | State |
|---|---|
| Constitution | [`.specify/memory/constitution.md`](.specify/memory/constitution.md) — v1.1.0, ratified |
| Spec | [`specs/001-folio-evidence-pipeline/spec.md`](specs/001-folio-evidence-pipeline/spec.md) — Approved |
| Plan (HLD/LLD/architecture) | [`specs/001-folio-evidence-pipeline/plan.md`](specs/001-folio-evidence-pipeline/plan.md) — Approved |
| Tasks | [`specs/001-folio-evidence-pipeline/tasks.md`](specs/001-folio-evidence-pipeline/tasks.md) — 65 of 76 complete |
| Pipeline (`src/folio/`) | **Implemented** — classify, parse (Docling + pdfplumber), chunk (4 strategies), enrich, embed/upsert, evaluate, CLI (`ingest`/`retry`/`status`/`search`/`trace`/`evaluate`). 115 tests passing |
| Manifest (`config/manifest.json`) | 1 of 3 document classes **approved** for production (`mdna_extract`); the other two remain `draft` — see Report 1 |
| Reports | [`reports/`](reports/) — classification/configuration, parsing/chunking, retrieval evaluation, and operating-guide/decision-memo deliverables all written (Reports 1–5) |
| Hosted evaluation UI (`web/`) | **Scaffolded, not deployed** — Next.js app, all four views and API routes implemented against placeholder Supabase/Pinecone config; needs real accounts provisioned before it does anything live (see "Evaluation access" below) |
| Demo video | Not yet recorded |

**What "1 of 3 classes approved" means in practice**: the pipeline will correctly *refuse* to ingest
a filing under `us_sec_10k_filing` or `uk_annual_report_accounts` today
(`ManifestNotApprovedError`) — this is by design, not a bug, until each has its own real evaluation
cycle. See [`reports/5_decision_memo.md`](reports/5_decision_memo.md) for the full recommendation on
what's safe to onboard now versus what needs more work first.

## What's here

- `Folio_Client_Brief (1).pdf`, `Folio_Engagement_Pack_Updated.pdf` — the source client materials this
  project is built from.
- `Questions/` — the 30-question golden dataset and the student question list, used to score every
  parsing/chunking/enrichment configuration before it's approved for production use.
- `data/Folio_Equity_Research_10_PDFs.zip` — the 10 supplied filings for Phase 1 (text + tables, no
  images yet).
- `src/folio/` — the pipeline itself: classification, parsing, chunking, enrichment, the Pinecone store
  wrapper, evaluation/scoring, and the `folio` CLI. `tests/` holds its 115-test suite.
- `config/manifest.json`, `config/class_signals.json` — the versioned registry of which document
  classes are approved for production, with which parser/chunking configuration, and the content
  signals used to recognize each class.
- `experiments/` — the real, recorded experiments behind every parser/chunking/enrichment decision in
  the manifest — nothing is promoted to production without a pointer back to one of these.
- `reports/` — the five written deliverables: classification & configuration, parsing & chunking,
  retrieval evaluation, the day-to-day operating guide, and the decision memo.
- `web/` — the hosted evaluation UI (Next.js + Supabase + Pinecone), scaffolded against placeholder
  credentials; not yet deployed (see Status above).
- `specs/001-folio-evidence-pipeline/` — the spec, plan, and tasks for this feature.
- `AI-GOVERNANCE.md`, `SECURITY.md` — quick-reference governance and security rules; the full rules live
  in the constitution.

## Evaluation access

> **Not yet deployed.** The hosted evaluation UI (`web/`, User Story 5) is built and scaffolded, but
> there's no live URL yet — it needs a real Supabase project and seeded evaluator account provisioned
> first (see Status above). Once deployed, this section will be filled in with:
> - the live URL, and
> - a seeded, demo-only evaluator login (username/password) created specifically for grading.
>
> That login is intentionally documented here, since it only gates a non-production, read-mostly demo of
> public company-filing data — see spec.md FR-038. It is **not** an infrastructure secret (see below) and
> will be rotated/disabled once evaluation is complete.

**In the meantime, every capability the hosted UI exposes already works from the CLI** (FR-037 requires
this) — see [`reports/4_operating_guide.md`](reports/4_operating_guide.md) for `folio search`/`trace`/
`evaluate`/`status` usage, once `.env` is configured per the credentials section below.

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
