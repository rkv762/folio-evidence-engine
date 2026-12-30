# Implementation Plan: Folio Evidence Search & Ingestion Pipeline

**Branch**: `001-folio-evidence-pipeline` | **Date**: 2026-12-29 | **Spec**: [spec.md](./spec.md)

**Status**: Approved — reviewed and given "go ahead" per the Spec-First workflow (Constitution Principle X);
see `tasks.md`'s prerequisite line and `README.md`'s Status table.
This plan describes **how** the spec will be met; it authorizes no application code by itself.

## Summary

Build a lab-then-factory system: an **experiment lab** that compares parsers, chunking strategies, and
enrichment approaches per document class against the 30-question golden dataset (plus a held-out set),
and a **production pipeline** that applies the lab's approved choices — recorded in a versioned
configuration registry (manifest) — to any new filing with one command, safely and repeatably. A hosted,
single-login evaluation UI sits on top of the same pipeline so the evaluation team can review the result
without running anything locally.

**Hosting decision (per your direction)**: the dynamic UI is hosted on **Vercel**; **Supabase** provides
Postgres (run history / manifest metadata) and Auth (the one seeded evaluator login — never a hardcoded
password in code); **AWS is used only if** the Python parsing/ingestion step turns out too heavy for
Vercel's serverless function limits (Docling in particular downloads layout models and can be slow/large
on cold start) — in that case the ingestion pipeline runs as a small AWS job (Lambda container image or a
scheduled/triggered Fargate task) that the Vercel UI triggers and polls, while the UI's own read path
(search, trace, review) never needs AWS at all, since it only queries Pinecone + Supabase directly.

## Technical Context

**Language/Version**: Python 3.11+ for the ingestion pipeline (the PDF-parsing ecosystem — Docling,
pdfplumber — is Python-first); TypeScript/Next.js for the hosted UI (your usual stack, and what Vercel is
built for).

**Primary Dependencies — pipeline**:
- `docling` — layout/table-model-based PDF parser (Parser A, FR-005)
- `pdfplumber` + `pypdfium2` — position-based text-layer parser (Parser B) and page-image rendering for
  the Review view
- `pinecone` (Python SDK) — vector store; embedding model fixed at `llama-text-embed-v2` (FR-017)
- `pydantic` — typed records, manifest schema, and config validation
- `typer` (or `click`) — the CLI entry point (`folio ...`), used for local/operator runs and by whatever
  process (local, CI, or an AWS job) actually executes ingestion
- `tenacity` (or equivalent) — retry-with-backoff for transient Pinecone/Supabase errors

**Primary Dependencies — hosted UI** (Next.js on Vercel):
- `@supabase/supabase-js` + `@supabase/ssr` — Auth (evaluator login) and Postgres access
- `@pinecone-database/pinecone` (JS client) — read-only `search`/`trace` calls from API routes
- A small component library for a professional, consistent look (shadcn/ui on Tailwind is a reasonable
  default — plan-level detail, revisit at build time)

**Storage**: Local/job filesystem for raw files / parsed blocks / chunks / run logs during ingestion
(Constitution Principle IV); **Supabase Postgres** for run/status history and the configuration registry
(manifest) metadata so the hosted UI can read it without filesystem access; Pinecone for the vector index
(one namespace per experiment during the lab phase, FR-021; one namespace per approved config in
production).

**Testing**: `pytest` for the pipeline (classification rules, continuation-check logic, ID stability, the
scorer itself using fabricated right/partial/wrong results, and an integration test against a filing
outside the original 10); `vitest`/Playwright (plan-level detail) for the Next.js UI's own logic once it
exists — the UI has no business logic of its own to speak of (FR-031 analog below), so this stays thin.

**Target Platform**: Vercel (hosted UI + API routes) + Supabase (Postgres + Auth) as the primary, always-
on evaluation surface; the ingestion pipeline itself runs wherever is simplest first (operator's machine
or CI) and only moves to an AWS job if Vercel's function limits prove insufficient for Docling.

**Project Type**: Python CLI + library for ingestion (unchanged), plus a separate Next.js web application
for the hosted, authenticated evaluation UI — a frontend/backend split, not a single local tool.

**Performance Goals**: Not latency-critical (this is a research-desk tool, not a live product); the
binding constraint is the Pinecone Starter plan's **token allowance** (≈10M tokens/model/month through
2026-12-31, 5M/month after), so the pipeline must estimate token cost before a full run and support
embedding-caching by text to avoid re-embedding unchanged content.

**Constraints**: No credential ever on disk inside the repo (Constitution Principle V); every pipeline
stage resumable/retryable (Principle III); Pinecone upsert batch limits (1,000 records/2MB, or 96 records
if using Pinecone-side embedding) and the 40KB per-document metadata limit must be respected.

**Scale/Scope**: 10 filings / ~780 pages for Phase 1; the architecture must not need a code change to
onboard an 11th filing of a recognized class (FR-023, SC-006).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-checked after Phase 1 design below.*

| Principle | How this plan satisfies it |
|---|---|
| I. Evidence Traceability | Every `Record` (data model below) carries filename, page range, section, position; the CLI's `trace` command and the Review view both resolve a record back to a rendered source page. |
| II. Empirical Parsing & Chunking | §Phase 0 Research names the exact pages and checks used to compare Docling vs. pdfplumber and the three chunking strategies; no config is "approved" without a linked experiment ID. |
| III. Idempotent, Auditable Pipeline | §LLD "Record ID & Idempotency" below: deterministic ID scheme + confirm-after-write; `folio status`/`folio retry` surface per-file outcome. |
| IV. Separation of Concerns in Storage | §Project Structure: `artifacts/originals|parsed|chunks/` and `artifacts/runs/` are distinct, append-only, never overwritten in place. |
| V. Credential & Secret Hygiene | Credentials read only from environment variables (`PINECONE_API_KEY`, etc.) via `.env` (git-ignored) or a secret manager; `.env.example` ships with variable *names* only. |
| VI. Human-in-the-Loop | `review_flag` + `review_reason` fields on `Chunk`/`Filing`; nothing with an open flag is presented to an analyst as plain, trusted text. |
| VII (orig.) → folded into VI/VIII | — |
| VIII. Classify Before Configuring | §LLD "Classification" below: rule evaluation returns zero/one/many matches; zero or many ⇒ `needs_review`, never a forced nearest-class guess. |
| IX. Fair, Pre-Registered Experiments | §Phase 0: one Pinecone namespace per experiment, scoring rubric (strict/accepted pages) fixed in spec.md before any run, held-out question set reserved until the final check. |
| X. Spec-First Development | This plan itself requires your approval before `/speckit-tasks` → `/speckit-implement` proceeds; no code is written against it yet. |

No violations requiring the Complexity Tracking table below at this stage.

## High-Level Design (HLD)

### System context

```mermaid
flowchart LR
    subgraph Inputs
        PDF[New filing PDF]
        Golden[30-question golden dataset]
        HeldOut[Held-out question set]
    end

    subgraph Lab["Experiment Lab (offline, human-reviewed)"]
        Explore[Document Exploration]
        Classify[Classification Rules]
        Parse[Parser Comparison<br/>Docling vs pdfplumber]
        Chunk[Chunking Comparison<br/>Recursive / Structure-aware / Parent-child]
        Eval[Retrieval Evaluation<br/>strict + accepted scoring]
        Manifest[(Configuration Registry<br/>manifest.json)]
    end

    subgraph Factory["Production Pipeline (operator-run, one command)"]
        Discover[Discover]
        PClassify[Classify]
        PParse[Parse + Validate]
        PChunk[Chunk + Enrich]
        Embed[Embed]
        Upsert[Upsert]
        Verify[Verify + Log]
    end

    subgraph Store["Vector Store"]
        Pinecone[(Pinecone<br/>namespace per approved config)]
    end

    subgraph Access["Analyst / Operator / Reviewer / Evaluator Access"]
        CLI[folio CLI<br/>operator / local use]
        WebUI["Hosted evaluation UI<br/>(Next.js on Vercel)"]
        Auth[(Supabase Auth<br/>one seeded evaluator login)]
    end

    PDF --> Explore --> Classify --> Parse --> Chunk --> Eval
    Golden --> Eval
    HeldOut -. final check only .-> Eval
    Eval --> Manifest

    PDF --> Discover --> PClassify --> PParse --> PChunk --> Embed --> Upsert --> Verify --> Pinecone
    Manifest --> PClassify
    Manifest --> PParse
    Manifest --> PChunk

    CLI --> Discover
    CLI --> Pinecone
    WebUI -- gated by --> Auth
    WebUI -- read-only search/trace/status --> Pinecone
    WebUI -- run history, manifest metadata --> Manifest
```

### Component responsibilities

| Component | Responsibility | Does **not** do |
|---|---|---|
| Classification | Assign a filing to a document class from content signals; route no-match/multi-match to review | Guess a class from the filename |
| Parsers (Docling, pdfplumber) | Produce a common `ParsedBlock` stream (text/table, page, position, heading path) | Decide chunk boundaries or retrieval relevance |
| Chunkers (recursive, structure-aware, parent-child) | Turn `ParsedBlock`s into `Chunk`s under one strategy | Call the embedding model or write to Pinecone |
| Enrichment | Attach company/period/currency/unit/section/table-title labels in a **separate** field from original text | Alter or "fix" original text |
| Configuration Registry (manifest) | Versioned, per-class record of the approved parser/chunker/enrichment/validation rules, each pointing to its justifying experiment | Contain unapproved/experimental settings used in production |
| Production Pipeline | Discover → classify → parse → validate → chunk/enrich → embed → upsert → verify, per the manifest | Make its own parsing/chunking decisions — it only *applies* the manifest |
| CLI | Single operator-facing surface (`ingest`, `retry`, `status`, `search`, `trace`) | Contain business logic duplicated from the library |
| Hosted Evaluation UI (Next.js/Vercel) | Thin, gated, read-mostly layer: auth check, then the same search/trace/status queries the CLI uses, against Pinecone + Supabase | Reimplement parsing, chunking, classification, or scoring logic |

## Low-Level Design (LLD)

### 1. Document model & classification

```mermaid
flowchart TD
    A[New PDF] --> B{Extract text signals<br/>e.g. form markers, statement<br/>headings, recurring section titles}
    B --> C{How many classes'<br/>required-signal sets match?}
    C -->|exactly 1| D[Assign class]
    C -->|0| E[needs_review:<br/>no class matched]
    C -->|>1| F[needs_review:<br/>ambiguous — N classes matched]
    D --> G[Load class config from manifest]
```

Classes themselves (how many, which signals) are **not** fixed in this plan — they are an output of
Phase 0 research against the actual 10 filings, per spec.md's Cross-Check Notes. The *mechanism* above
(content-signal rules, exactly-one-match required, review otherwise) is fixed now (Constitution VIII).

### 2. Parsed block — common schema (both parsers normalize into this)

```python
class ParsedBlock(BaseModel):
    block_id: str                 # stable within a document: hash(doc_id, page, position)
    document_id: str              # content hash of the source PDF
    page: int                     # physical PDF page, counted from 1
    position: int                 # reading-order index within the page
    block_type: Literal["paragraph", "table", "heading", "footnote"]
    text: str                     # for tables: a canonical cell-grid serialization, not flattened prose
    table_cells: list[list[str]] | None
    heading_path: list[str]       # e.g. ["Notes", "(9) Segment Reporting"]
    parser: Literal["docling", "pdfplumber"]
    warnings: list[str]           # e.g. "heading carried from page 45"
```

### 3. Table-continuation rule (FR-010/FR-011)

A heading/column set is carried from page *N* to page *N+1* only if **all** hold:
1. The table is the last content on page *N* (ignoring running footers).
2. Page *N+1* opens with table rows (ignoring running headers).
3. Column count and position match between the two pages.
4. Page *N+1* introduces no new table title and no conflicting year/entity/unit.
5. Both pages are in the same section.

Any failing check ⇒ the row is kept, flagged `heading_not_carried`, and no heading is invented. This is
implemented as a pure function over two `ParsedBlock` groups so it is independently unit-testable against
fabricated edge cases (same-table-different-year, group-vs-company-only, sideways-split tables) without
needing a live parser run.

### 4. Chunk & enrichment schema

```python
class Chunk(BaseModel):
    chunk_id: str                 # hash(document_id, manifest_version, strategy, position)
    source_block_ids: list[str]
    strategy: Literal["recursive", "structure_aware", "parent_child"]
    original_text: str            # untouched source text — Constitution Principle III analog (text kept separate)
    enrichment: dict[str, str]    # company, period, currency, unit, section_path, table_title, columns — separate field
    token_count: int
    review_flag: bool
    review_reason: str | None
```

**Context-preservation (FR-012a/FR-015a)**: each strategy's chunk-boundary function MUST run the six
scenarios in FR-015a and must not emit a boundary that cuts a table's headings from its rows, a sentence/
bullet mid-way, or a figure from the label identifying it — the boundary function extends the chunk (up
to a documented maximum) or carries the needed heading/unit forward (reusing the FR-010 continuation
carry-forward mechanism) rather than cutting through. This is implemented and unit-tested per-strategy
(`chunk.py`), not bolted on afterward: the comparison in Phase 3 (US2) reports, per strategy, which of the
six scenarios it preserved and which it failed (SC-010) — a strategy that fails one is still reported, not
silently excluded.

### 5. Record ID & idempotency (FR-025, SC-004/SC-005)

```
document_id = sha256(pdf_bytes)                       # renaming the file changes nothing
chunk_id    = sha256(document_id, manifest_version, strategy, position_in_document)
record_id   = chunk_id                                 # 1:1 with what's upserted
```

- Same file + same manifest version ⇒ same IDs ⇒ Pinecone **overwrites**, never duplicates.
- A manifest version bump for a class ⇒ new IDs are written and *confirmed present* before old IDs (read
  from that document's run history) are deleted — never the reverse.
- A file is marked `completed` only after a **post-write read-back** confirms the expected record count —
  not merely after the upsert call returns without error (eventual-consistency safe).

### 6. Pipeline run states

```mermaid
stateDiagram-v2
    [*] --> Discovered
    Discovered --> Classified
    Classified --> NeedsReview: no/multiple class match
    Classified --> Parsed
    Parsed --> NeedsReview: validation failed (no text, no numbers, unit missing on a statement)
    Parsed --> Chunked
    Chunked --> Embedded
    Embedded --> Upserted
    Upserted --> Verified: read-back count confirmed
    Verified --> Completed
    Embedded --> Failed: transient error
    Upserted --> Failed: transient error
    Failed --> Retrying: folio retry
    Retrying --> Embedded
    NeedsReview --> [*]
    Completed --> [*]
```

### 7. Configuration registry (manifest) — shape

Finalized only after Phase 0/1 experiments (its exact field list is a research output, not fixed here),
but its contract is: every field a class entry carries must be traceable to the experiment that produced
it, and a class is used in production only when `status: "approved"`.

```json
{
  "manifest_version": "0.1.0",
  "embedding": { "model": "llama-text-embed-v2", "dimension": 1024 },
  "retrieval": { "top_k": 3, "filters": false, "rerank": false },
  "unknown_class_action": "review",
  "classes": {
    "<class-name>": {
      "status": "draft | approved",
      "match": { "all": ["<signal>", "..."], "none": ["<signal>", "..."] },
      "parser": { "default": "docling | pdfplumber", "fallback": "docling | pdfplumber" },
      "chunking": { "strategy": "recursive | structure_aware | parent_child", "max_tokens": 0 },
      "enrichment": ["company", "period", "currency", "unit", "section_path", "table_title", "columns"],
      "validation": { "numbers_kept": "required", "unit_present": "required" },
      "evidence": "<pointer to the experiment report that justifies this class's settings>"
    }
  }
}
```

### 8. CLI surface (FR-023/024/026/027)

| Command | Effect |
|---|---|
| `folio ingest [--dry-run]` | Processes everything new under the inbox; `--dry-run` reports token estimate and planned actions without writing |
| `folio retry` | Retries only failed files |
| `folio status` | Lists every file's outcome: completed / skipped / needs_review / failed, with reasons |
| `folio search "<question>"` | Top-3 matches with company/year/unit/scope/page |
| `folio trace <record-id>` | Walks a record back to its chunk, parsed block, and source page |
| `folio evaluate` | Runs the golden (and, on request, held-out) question set against the current manifest and scores it |

### 9. Hosted evaluation UI (User Story 5) — architecture

A Next.js app (`web/`) deployed on Vercel, with four views (Operations, Research, Review, Engineering),
gated by a single Supabase Auth login (one seeded evaluator account — see Credentials below):

- **Auth**: Supabase Auth email/password, checked via Next.js middleware on every route; no route under
  the four views renders without a valid session.
- **Research / Review / Engineering views**: Next.js API routes call Pinecone's JS client (read-only
  search/trace) and Supabase Postgres (run history, manifest metadata) directly. No Pinecone or Supabase
  service-role credential ever reaches the browser — API routes run server-side on Vercel, and the
  browser only ever calls Folio's own `/api/*` routes.
- **Chunking-strategy selector (Research view, FR-033a/FR-033b)**: the question box carries a strategy
  picker, populated from `config/manifest.json`'s approved strategies for the question's document class
  (read via `/api/manifest`, not hardcoded in the UI). `/api/search` accepts an optional
  `strategy`/`namespace` parameter and queries that experiment's Pinecone namespace (FR-021 — namespaces
  already separate strategies) instead of only the single production default. Selecting two strategies
  calls `/api/search` once per selection and renders the result sets side by side, each panel labeled with
  its strategy name — never merged into one list, so the evaluator always knows which chunking choice
  produced which passage.
- **Operations view (triggering an ingestion run)**: the UI never runs Docling/pdfplumber itself (wrong
  runtime for Python ML dependencies); it either (a) calls a small backend endpoint that enqueues the run
  on whatever executes the pipeline (operator's machine, CI, or the AWS fallback job), and polls Supabase
  for status, or (b) for evaluation purposes, simply **displays** the results of a run already performed
  ahead of time, if live-triggering turns out impractical to host safely. Which of (a)/(b) ships is a
  build-time decision once Vercel's constraints are tested against Docling — not fixed here.
- **Safety**: identical intent to FR-036's original local-only version, adapted for hosting — only the
  one seeded evaluator account can sign in (no public sign-up), no Pinecone/Supabase secret is ever sent
  to the browser, and every UI action still maps to one real backend command/query (FR-031), never a
  reimplementation.

## Phase 0: Research (prerequisite before design is finalized)

| Open question | How it will be closed |
|---|---|
| Exact document classes and their matching signals | Inspect all 10 filings' text; propose classes; validate signal uniqueness (a signal common to >1 class is a weak class boundary) |
| Which continuation-check extensions are needed beyond the 5 base rules | Run against the representative dev/confirmation page sets from spec.md; extend only on a documented real failure |
| Exact chunk-size starting points for each strategy | Start from Pinecone/`llama-text-embed-v2`'s 2,048-token input limit and the largest observed table's token count; tune from Phase 0/3 results |
| SQLite schema for run history | Minimal: `runs`, `file_outcomes`, `record_ids_by_document_version` tables — designed once the manifest's shape is known (registry comes after experiments, not before) |

Research outputs land in `specs/001-folio-evidence-pipeline/research.md` (not yet written — produced
during `/speckit-tasks` execution of the exploration/parsing/chunking tasks, since it is itself an
experimental output, not an upfront design decision).

## Project Structure

### Documentation (this feature)

```text
specs/001-folio-evidence-pipeline/
├── spec.md
├── plan.md                 # this file
├── research.md              # Phase 0 output — written once experiments run
├── data-model.md            # formalizes the Pydantic models in §LLD above
├── quickstart.md            # operator quickstart, mirrors README
├── contracts/                # CLI command contracts (inputs/outputs), if the team wants them explicit
└── tasks.md                  # /speckit-tasks output — NOT created by this plan
```

### Source code (repository root)

```text
project-folio/
├── data/                               # supplied filings (read-only; FR constraint)
├── Questions/                          # golden dataset + student questions (read-only)
├── src/folio/
│   ├── document.py                     # ParsedBlock, Chunk, Record models
│   ├── classify.py                     # classification rules + review routing
│   ├── parse_pages.py                  # Docling/pdfplumber adapters → common ParsedBlock
│   ├── continuation.py                 # table-continuation rule (pure function, heavily unit-tested)
│   ├── chunk.py                        # the three chunking strategies
│   ├── enrich.py                       # enrichment, kept separate from original_text
│   ├── manifest.py                     # load/validate the configuration registry
│   ├── pipeline.py                     # discover → ... → verify orchestration
│   ├── store.py                        # Pinecone client wrapper (namespaces, batched upsert, read-back verify)
│   ├── evaluate.py / score.py          # golden-dataset + held-out scoring (strict/accepted)
│   └── cli.py                          # `folio ...` entry point (operator / local / CI use)
├── tests/
│   ├── test_rules.py                   # classification + continuation-check unit tests
│   ├── test_parsing.py                 # key-cell checks on dev/confirmation pages
│   ├── test_chunks.py
│   ├── test_pipeline.py                # new file / unchanged rerun / renamed file / corrupt PDF / mid-upsert failure
│   └── test_store_and_score.py
├── artifacts/                          # git-ignored: originals | parsed | chunks | runs (generated, not source)
├── config/manifest.json                # the approved registry (Phase 4 output)
├── inbox/                              # new filings land here for `folio ingest`
├── experiments/                        # per-experiment settings/results (00_setup .. 04_evaluate)
├── reports/                            # final deliverables: classification strategy, parsing/chunking report,
│                                        # retrieval evaluation, operating guide, decision memo
├── web/                                 # Next.js hosted evaluation UI, deployed on Vercel
│   ├── app/
│   │   ├── (auth)/login/                # Supabase Auth login page
│   │   ├── operations/                  # FR-032 equivalent
│   │   ├── research/                    # FR-033 equivalent
│   │   ├── review/                      # FR-034 equivalent
│   │   └── engineering/                 # FR-035 equivalent
│   ├── app/api/                         # server-side routes: the only code that touches
│   │                                    # Pinecone/Supabase service credentials
│   ├── middleware.ts                    # auth gate on every route above
│   └── package.json / .env.local.example
├── .env.example                        # pipeline variable NAMES only — see Credentials below
├── SECURITY.md / AI-GOVERNANCE.md
└── .specify/, specs/                   # this spec-driven workflow's own files
```

**Structure Decision**: Two deployable units sharing one repo — the Python CLI/library (ingestion +
evaluation, unchanged core design) and a separate Next.js app (`web/`) for the hosted, authenticated
evaluation UI, deployed independently on Vercel. This is a frontend/backend split (Option 2 of the
template), chosen because the evaluation team needs a hosted, always-on UI (your direction), while the
PDF-parsing pipeline stays in Python where Docling/pdfplumber live — the two don't need to share a runtime,
only Pinecone and Supabase as the handoff points.

## Credentials (per your request, and Constitution Principle V)

Two different kinds of "credential" are in play here, and they're handled differently on purpose:

**1. Infrastructure secrets (Pinecone API key, Supabase service-role key, etc.)** — these protect real
systems and cost money/expose data if leaked. They are **never** written into `README.md`, any spec/plan
file, or any other committed file:

- `.env.example` (committed, pipeline) and `web/.env.local.example` (committed, Next.js app) list required
  variable **names** with placeholder/empty values, e.g.:
  ```
  PINECONE_API_KEY=
  SUPABASE_SERVICE_ROLE_KEY=
  ```
- Locally, the operator copies these to `.env` / `.env.local` (both git-ignored) and fills in real values.
- On Vercel, the same variable names are set as Vercel Environment Variables (Project Settings →
  Environment Variables) — never committed, never visible in the repo.
- On Supabase, the service-role key lives only in Supabase's own dashboard/API settings and in the
  deployment platform's env vars, never in code.

**2. The evaluator's own login to the hosted demo** — this is *not* an infrastructure secret; it's a
single seeded account whose only purpose is letting the grading team into a read-mostly, non-production
demo of public company-filing data. Per your request, this one **is** documented in `README.md` for the
evaluation team, under a clearly labeled "Evaluation access" section, with a note that it is a demo-only
account meant to be disabled or have its password rotated after grading — because even a low-stakes
credential left live indefinitely is still worth closing out. The evaluator account itself is created
through Supabase Auth (its dashboard or `supabase auth` admin API) at deploy time, not hardcoded in the
Next.js app's source.

## Complexity Tracking

*No Constitution Check violations at this stage — table intentionally left empty.*

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| — | — | — |
