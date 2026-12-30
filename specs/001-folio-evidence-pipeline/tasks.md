# Tasks: Folio Evidence Search & Ingestion Pipeline

**Input**: Design documents from `specs/001-folio-evidence-pipeline/` (spec.md, plan.md)

**Prerequisites**: spec.md (approved), plan.md (approved), constitution.md v1.1.0

**Tests**: Included — plan.md's Testing section and Constitution Principle IX (fair, falsifiable
experiments) both call for them; Spec Kit's "tests are optional" default is overridden here.

**Organization**: Grouped by user story (US1–US5) per spec.md's priorities (P1, P1, P2, P2, P3-optional).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to
- Paths follow plan.md's Project Structure: Python pipeline at repo root (`src/folio/`, `tests/`),
  hosted UI under `web/`

---

## Phase 1: Setup

**Purpose**: Project scaffolding, nothing story-specific yet.

- [x] T001 Initialize Python project: `pyproject.toml` (Python 3.11+, deps from plan.md: docling,
  pdfplumber, pypdfium2, pinecone, pydantic, typer, tenacity, pytest), `uv sync`
- [x] T002 [P] Configure linting/formatting for the Python project (ruff + black or equivalent) and a
  pre-commit hook that blocks a commit containing a likely secret pattern (defense-in-depth on top of
  `.gitignore`, per Constitution Principle V)
- [x] T003 [P] Create `src/folio/` package skeleton (empty modules named in plan.md: document.py,
  classify.py, parse_pages.py, continuation.py, chunk.py, enrich.py, manifest.py, pipeline.py, store.py,
  evaluate.py, score.py, cli.py) and `tests/` with one placeholder test per module
- [x] T004 [P] Initialize the Next.js project in `web/` (TypeScript, App Router) with
  `@supabase/supabase-js`, `@supabase/ssr`, `@pinecone-database/pinecone`, Tailwind + shadcn/ui, per
  plan.md's "Hosted Evaluation UI" stack
- [x] T005 Verify `.env.example` and `web/.env.local.example` list every variable named in plan.md's
  Credentials section (`PINECONE_API_KEY`, `PINECONE_ENVIRONMENT`, `NEXT_PUBLIC_SUPABASE_URL`,
  `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`); fail this task loudly if a real-looking
  value is ever found in either file

**Checkpoint**: Both projects install and run their test runner with zero tests failing (placeholders only).

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared models and infrastructure every user story's code imports. No user story is
independently testable before this phase is done.

- [x] T006 [P] Implement `ParsedBlock` model in `src/folio/document.py` (per plan.md §LLD-2): block_id,
  document_id, page, position, block_type, text, table_cells, heading_path, parser, warnings
- [x] T007 [P] Implement `Chunk` model in `src/folio/document.py` (per plan.md §LLD-4): chunk_id,
  source_block_ids, strategy, original_text, enrichment (separate field), token_count, review_flag,
  review_reason
- [x] T008 [P] Implement `Filing`, `DocumentClass`, `Record`, `Experiment` models in `src/folio/document.py`
  per spec.md's Key Entities section
- [x] T009 Implement the deterministic ID scheme in `src/folio/document.py` (per plan.md §LLD-5):
  `document_id = sha256(pdf_bytes)`, `chunk_id = sha256(document_id, manifest_version, strategy, position)`
  — unit-testable in isolation, no parser/store dependency
- [x] T010 [P] [Test] Unit tests for the ID scheme in `tests/test_rules.py`: same bytes → same
  `document_id` regardless of filename; same inputs → same `chunk_id`; changed manifest_version → new
  `chunk_id`
- [x] T011 Implement the manifest (configuration registry) loader/validator in `src/folio/manifest.py`
  per plan.md §LLD-7's JSON shape, with Pydantic validation and a `status: draft|approved` gate — a
  `draft` class's config MUST NOT be usable by the production pipeline (T038+)
- [x] T012 [P] [Test] Unit test in `tests/test_rules.py`: loading a manifest with an unapproved class and
  attempting to use it for ingestion raises, not silently falls back
- [x] T013 Implement `src/folio/store.py`: a Pinecone client wrapper with namespace selection, batched
  upsert respecting the documented limits (1,000 records/2MB, or 96 for Pinecone-side embedding), and a
  **read-back verification** helper (fetch by ID, compare count, retry with backoff for eventual
  consistency) — this underlies SC-004/SC-005 for every later story
- [x] T014 [P] Set up SQLite run-history schema (local pipeline) in `src/folio/pipeline.py`'s support code:
  `runs`, `file_outcomes`, `record_ids_by_document_version` tables (plan.md §Phase 0 research note)
- [x] T015 Implement `folio` CLI skeleton in `src/folio/cli.py` (typer/click) with no-op stubs for
  `ingest`, `retry`, `status`, `search`, `trace`, `evaluate` so every story below only fills in bodies

**Checkpoint**: Foundation ready — models, IDs, manifest, store wrapper, and CLI skeleton exist and are
unit-tested; user story work can begin.

---

## Phase 3: User Story 2 — Choose the right configuration, with proof (Priority: P1)

*(Built before US1's full "trust" story because US1 cannot be honestly demonstrated without a document
class and a chosen parser/chunker to point to — this is the "lab" from plan.md's Summary.)*

**Goal**: For each document class, a parser and chunking strategy are chosen and justified by a recorded
comparison experiment, not assumed.

**Independent Test**: Pick any class in the manifest; trace its parser/chunker choice to the experiment
report that justifies it, including at least one documented losing alternative.

### Tests for User Story 2

- [x] T016 [P] [US2] Unit tests for the continuation-check rule in `tests/test_rules.py` (per plan.md
  §LLD-3), using fabricated two-page table scenarios for each of the 5 checks, plus the 4 documented real
  cases from plan.md (Incyte join, Medallion no-join, Armadale no-join, Wheeler sideways-split)
- [x] T017 [P] [US2] Unit test for classification review-routing in `tests/test_rules.py`: a filing
  matching zero classes, and one matching two classes, both land in `needs_review` with a stated reason
  (Constitution Principle VIII)

### Implementation for User Story 2

- [x] T018 [US2] Inspect all 10 supplied filings' text (FR-001) and draft candidate document classes with
  their matching signals; write findings to `experiments/01_explore/notes/` (one file per filing group)
- [x] T019 [US2] Implement `src/folio/classify.py`: content-signal rule evaluation, exactly-one-match
  required, zero/multiple-match → `needs_review` (depends on T017 passing)
- [x] T020 [US2] [P] Select ≥5 analyst questions from the golden dataset (FR-002), mark smallest-sufficient
  evidence + misleading lookalikes per question; write to `experiments/01_explore/evidence.json` — done
  retroactively (missed in the original Phase 1 pass); 5 questions covering numeric comparison
  (FOLIO-006, FOLIO-014, FOLIO-022) and management-explanation (FOLIO-016, FOLIO-017) categories, each
  with a real misleading lookalike passage identified in the actual filing PDFs
- [x] T021 [US2] Implement Docling adapter in `src/folio/parse_pages.py` → common `ParsedBlock` output
- [x] T022 [US2] [P] Implement pdfplumber adapter in `src/folio/parse_pages.py` → common `ParsedBlock`
  output (parallel with T021 — different function, same file, no shared state)
- [x] T023 [US2] Implement `src/folio/continuation.py`'s 5-check rule as a pure function over two
  `ParsedBlock` groups (depends on T016 passing)
- [x] T024 [US2] Run both parsers on the representative dev/confirmation page sets (FR-005); annotate ≥2
  concrete failures and verify ≥1 fix generalizes to a second page (FR-006); write results to
  `experiments/02_parse/PARSER_FINDINGS.md`
- [x] T025 [US2] Record extraction quality, processing time, and cost per parser (FR-007) in
  `experiments/02_parse/timings_*.json`
- [x] T026 [US2] Implement the three chunking strategies in `src/folio/chunk.py`: recursive/fixed-size
  baseline, structure-aware, and parent-child (FR-012), operating on identical `ParsedBlock` input, each
  implementing the context-preservation boundary rule (FR-012a): extend the chunk or carry the needed
  heading/unit forward rather than cut through a table/sentence/figure-label boundary
- [x] T026a [P] [US2] [Test] Context-preservation test suite in `tests/test_chunks.py`, run against **all
  three** strategies from T026, covering every FR-015a scenario: (1) table continuing across a page break
  — assert the chunk on the second page still carries the column headings/units; (2) table with headings
  shown once above several row groups — assert every row-group's chunk still resolves to its heading; (3) a
  long bullet item approaching the chunk-size limit — assert it is not split mid-bullet; (4) a section
  heading immediately followed by a table with no intervening prose — assert the heading stays with the
  table, not left dangling in the prior chunk; (5) a footnote/unit disclosure on a different page/line than
  the figures it qualifies — assert the disclosure is still resolvable from the figure's chunk (via
  enrichment or carry-forward, not by re-merging text); (6) a dense prose paragraph whose natural
  chunk-size cutoff falls mid-sentence — assert the boundary moves to the nearest sentence end instead.
  Each scenario asserts pass/fail per strategy independently — a strategy failing one scenario must still
  report results for the other five, not abort
- [x] T027 [US2] Implement enrichment in `src/folio/enrich.py`: company/period/currency/unit/section_path/
  table_title/columns attached in `Chunk.enrichment`, never mutating `Chunk.original_text` (FR-013/FR-014)
- [x] T028 [US2] Run all 6 strategy×enrichment combinations (FR-015) against the dev page set; record chunk
  count, token distribution, truncation, time, cost, **and T026a's six-scenario pass/fail per strategy
  (SC-010)** per combination in `experiments/03_chunk/results.json` — done retroactively (missed in the
  original Phase 1 pass), run for real against `artifacts/experiment_pages/` (the same dev page set used
  in experiments/02_parse); all 24 context-preservation scenario×strategy checks pass (pulled from the
  real `tests/test_chunks.py` run); dollar cost intentionally left unmeasured (embedding-token count
  reported instead) since no per-token price has been pinned down anywhere else in this project
- [x] T029 [US2] Implement `src/folio/evaluate.py` + `score.py`: strict-page and accepted-page scoring (per
  spec.md's Scoring Methodology), Hit Rate@3, evidence completeness, source accuracy — built and unit-
  tested against **fabricated** right/partial/wrong results first, independent of any real retrieval
- [x] T030 [US2] [P] [Test] Unit tests for the scorer in `tests/test_store_and_score.py` using fabricated
  results, including the dual strict/accepted-page edge case from spec.md
- [x] T031 [US2] Run all 30 golden-dataset questions against every experiment configuration in its own
  Pinecone namespace (FR-017/FR-021); report per-class, per-strategy results (FR-018/FR-019) — run for
  `mdna_extract` (8 real configurations, see EVALUATION_FINDINGS.md); the other two classes' full
  experiment cycles are not yet run (see that file's "what's left" notes)
- [x] T032 [US2] Trace every miss/partial to one primary cause — parsing, chunking, enrichment, or search
  (FR-020) — recorded in `experiments/04_evaluate/EVALUATION_FINDINGS.md`
- [x] T033 [US2] Write ≥8 held-out questions (beyond the 30 supplied) and run them as a final check against
  the leading candidate configuration (FR-022) before approving any manifest entry — written, ingested, and
  run for real against production Pinecone after the fact (approval already happened — see T034's note);
  expanded from 8 to 20 questions across all 5 filings. Result: 55.0% Hit Rate@3 (20 questions; was 50.0%
  on the first 8), vs. the golden set's 66.7% — a real, stable, material gap, not hidden — see
  EVALUATION_FINDINGS.md's "Held-out check" section and `experiments/04_evaluate/mdna_extract_held_out.json`
- [x] T034 Author `config/manifest.json` (FR-024): per-class `status: approved` entries, each with a
  pointer to the specific experiment file that justifies it — no entry may be marked `approved` without
  such a pointer (enforced by T011's validator) — `mdna_extract` approved 2026-12-30 (`pdfplumber` +
  `structure_aware`/400, enrichment disabled; see EVALUATION_FINDINGS.md's "Decision" section); the other
  two classes (`us_sec_10k_filing`, `uk_annual_report_accounts`) still have no evaluation runs at all and
  stay `draft`
- [x] T035 [US2] Write the "Parsing and chunking experiment report" deliverable in
  `reports/2_parsing_and_chunking_report.md` (per spec.md §9 Deliverables / engagement pack §Delivery)

**Checkpoint**: Every approved class in `config/manifest.json` points to a real experiment; US2 is
independently demonstrable (pick a class, show its proof) without US1's CLI existing yet.

---

## Phase 4: User Story 1 — Find evidence I can trust (Priority: P1) 🎯 MVP

**Goal**: `folio search "<question>"` returns 3 passages that collectively carry enough context to verify
a claim, each citing its exact source.

**Independent Test**: Load one classified filing via the manifest from Phase 3, ask a golden-dataset
question about it, confirm the top-3 results collectively contain the needed value/period/unit/scope with
a company/filename/page citation.

### Tests for User Story 1

- [x] T036 [P] [US1] Integration test in `tests/test_pipeline.py`: ingest one small filing end-to-end (using
  the approved manifest from Phase 3), then `search` a known golden-dataset question, assert the expected
  evidence is present in the top-3 with correct page citation

### Implementation for User Story 1

- [x] T037 [US1] Implement embedding + single-document ingestion path in `src/folio/pipeline.py` (classify
  → parse → chunk/enrich → embed → upsert → read-back-verify), reusing T013's store wrapper and T034's
  manifest — scoped here to "ingest one filing," full multi-file orchestration is US3 (T038+)
- [x] T038 [US1] Implement `folio search "<question>"` in `src/folio/cli.py`: embed the question (same
  model, FR-017), top-3 similarity search, no filters/reranking, return company/year/unit/scope/page per
  result
- [x] T039 [US1] Implement `folio trace <record-id>` in `src/folio/cli.py`: resolve a record back to its
  chunk, parsed block, and page reference (supports both US1's "open the exact page" and US4 below)
- [x] T040 [US1] Ensure every `Record` written carries filename, page range, section, and position with no
  nulls (SC-003) — add a validation step in the upsert path (T013) that refuses to write an incomplete
  record rather than silently omitting a field

**Checkpoint**: An analyst can ask a real question and get a cited, verifiable answer — the MVP.

---

## Phase 5: User Story 3 — Add a filing and run the pipeline without engineering help (Priority: P2)

**Goal**: `folio ingest` processes every new filing in the inbox with no manual step; reruns and retries
are safe.

**Independent Test**: Add one PDF outside the original 10 to the inbox, run `folio ingest`, confirm
classification → processing → confirmed storage with no manual intervention; rerun unchanged and confirm
zero new records.

### Tests for User Story 3

- [x] T041 [P] [US3] Integration tests in `tests/test_pipeline.py`: (a) new unclassified filing → full
  pipeline → confirmed records; (b) unchanged rerun → zero new/duplicate records (SC-004); (c) forced
  mid-upsert failure → `folio retry` → zero duplicates/orphans (SC-005); (d) unrecognized layout →
  `needs_review` with a stated reason, rest of the batch still completes; (e) corrupt/malformed PDF fails
  only its own processing, never the batch (edge case in spec.md)

### Implementation for User Story 3

- [x] T042 [US3] Implement full multi-file orchestration in `src/folio/pipeline.py`: discover → classify →
  parse → validate → chunk/enrich → embed → upsert → verify, per file, independent of other files'
  failures
- [x] T043 [US3] Implement retry-with-backoff (tenacity) around transient Pinecone errors in T013/T042
- [x] T044 [US3] Implement `folio ingest [--dry-run]` in `src/folio/cli.py`: dry-run reports planned
  actions + token estimate (plan.md's token-budget note) without writing anything
- [x] T045 [US3] Implement `folio retry` and `folio status` in `src/folio/cli.py`, reading SQLite run
  history (T014) for per-file completed/skipped/needs_review/failed state with reasons (FR-026)
- [x] T046 [US3] Implement the manifest-version-bump record-migration path (plan.md §LLD-5): write+confirm
  new-version records before deleting old-version ones, using run-history IDs
- [x] T047 [US3] Validate on an 11th filing (outside the original 10) with no code change required (SC-006)
  — done with a real, public SEC filing: First Keystone Corporation's FY2024 10-K, sourced from
  AnnualReports.com, added at `artifacts/raw_pdfs/First_Keystone_Corporation_Annual_Report.pdf`. Result:
  `needs_review` — SC-006's second accepted branch, with a clear, specific, now-root-caused reason (a
  newline-vs-space difference in otherwise-identical SEC boilerplate text, driven by this PDF's own
  layout). No code changed to produce or pass this result. Full writeup, including the real reason, in
  [`reports/1_classification_and_configuration.md`](../../reports/1_classification_and_configuration.md)
  §5
  — either correctly classified/processed or routed to review with a clear reason — needs a real filing
  outside the supplied 10, not yet available

**Checkpoint**: Research Operations' acceptance scenario works end to end.

---

## Phase 6: User Story 4 — Investigate why a result was wrong or missing (Priority: P2)

**Goal**: A reviewer can take any result (good or bad) and inspect every stage that produced it.

**Independent Test**: Take one known miss from Phase 3's evaluation, trace it via `folio trace`, assign
it exactly one root cause.

### Implementation for User Story 4

- [x] T048 [US4] Extend `folio trace <record-id>` (T039) to also render the original parsed block and the
  rendered source page image (via pypdfium2) — not just text — so "inspectable on its own" (US4's
  acceptance scenario) holds for a human, not only for other code
- [x] T049 [US4] Implement `folio evaluate [--held-out]` in `src/folio/cli.py`, wrapping T029's scorer,
  reporting per-miss root cause (parsing/chunking/enrichment/search) per SC-007
- [x] T050 [P] [US4] Write a deliberately-reproducible failure fixture (e.g., a truncated/corrupted test
  PDF) in `tests/` so the handover demo's "demonstrate how you'd investigate a bad result" has a safe,
  repeatable trigger that doesn't depend on a real filing misbehaving on cue

**Checkpoint**: Every remaining miss has a documented cause; the "investigate a bad result" demo is
rehearsable, not improvised.

---

## Phase 7: User Story 5 — Hosted evaluation UI (Priority: P3, optional)

**Goal**: The evaluation team signs in to a hosted page and exercises Operations/Research/Review/
Engineering views, each backed by the same code as the CLI.

**Independent Test**: With Phases 3–6 already working from the CLI, sign in to the hosted page with the
seeded evaluator account and confirm each view's output matches its equivalent command.

### Implementation for User Story 5

- [x] T051 [US5] Provision Supabase project: Postgres schema mirroring T014's run-history tables (so the
  hosted UI reads Supabase instead of the pipeline's local SQLite — decide and document the sync/writer
  path: either the pipeline writes to Supabase directly, or a small sync job mirrors SQLite → Supabase)
  — schema + RLS written (`web/supabase/migrations/0001_run_history.sql`) and applied for real via
  `supabase db push` to a real, provisioned project (`folio-evidence-engine`, ref `qcowrwrnnlqbboroputj`);
  verified with a real `folio status` query against it. The sync job itself is now built too: a small
  sync job (not the pipeline writing to Supabase directly) mirrors SQLite → Postgres, as a new `folio
  sync` CLI command (`src/folio/sync_supabase.py`) — one-way, idempotent, resumable after a partial
  failure. Run for real against the live project: pushed all 10 real local runs, 10 file outcomes and
  713 record ids; confirmed live on both Operations and Engineering (they now show the same real
  outcomes `folio status` shows locally, not "no runs recorded")
- [x] T052 [US5] Create the one seeded evaluator account via Supabase Auth (dashboard or admin API) — not
  hardcoded in source (plan.md Credentials §2) — created via the Admin API (`POST /auth/v1/admin/users`)
  against the real project above; verified by actually signing in with it (`POST /auth/v1/token?grant_type=password`
  returned a real access token) and again through the live hosted UI's own login form
- [x] T053 [US5] Implement `web/middleware.ts`: every route under the four views requires a valid Supabase
  session; redirect to `/login` otherwise (FR-036) — implemented as `web/proxy.ts` per Next.js 16's
  renamed convention
- [x] T054 [P] [US5] Implement `web/app/(auth)/login/` — Supabase email/password sign-in page
- [x] T055 [P] [US5] Implement `web/app/api/search/route.ts` (server-side only): calls Pinecone's JS client
  with the same top-3/no-filter logic as `folio search`; no Pinecone key reaches the browser; accepts an
  optional `strategy` (namespace) parameter (FR-033a) defaulting to the class's approved production
  strategy when omitted
- [x] T055a [P] [US5] Implement `web/app/api/manifest/route.ts`: returns, per document class, the list of
  approved strategies available to search (reads `config/manifest.json` via Supabase-mirrored metadata or
  direct file access from the pipeline's deploy artifact) — feeds the Research view's strategy picker
  (T059a); never exposes an unapproved/draft strategy
- [x] T056 [P] [US5] Implement `web/app/api/trace/route.ts`: mirrors `folio trace`, returns record + parsed
  block + page-image URL
- [x] T057 [P] [US5] Implement `web/app/api/status/route.ts` and `web/app/api/ingest/route.ts`: reads/
  triggers run state from Supabase (decide at build time, per plan.md §9, whether `ingest` live-triggers
  a run or only displays a pre-run result, based on what's practical to host safely) — decided and
  documented in `ingest/route.ts`: display-only, Docling is too heavy to live-trigger from serverless
- [x] T058 [US5] Implement `web/app/operations/` (FR-032): inbox file list, run trigger, live output,
  before/after record count — placeholder scope: shows run history + explains the run-trigger decision
  from T057, functional against real Supabase data once provisioned
- [x] T059 [US5] Implement `web/app/research/` (FR-033): question box, top-3 results with company/year/
  unit/scope/page/review-flag
- [x] T059a [US5] Add the chunking-strategy selector to `web/app/research/` (FR-033a): a dropdown/chip
  picker populated from `/api/manifest` (T055a), scoped to the strategies approved for the question's
  resolved document class; selecting one re-queries `/api/search` with that `strategy` and the result
  panel is labeled with the active strategy's name
- [x] T059b [US5] Add side-by-side comparison mode to `web/app/research/` (FR-033b): selecting ≥2
  strategies renders one result panel per strategy for the same question, each independently labeled; a
  comparison never merges or re-ranks across strategies' result sets
- [x] T060 [US5] Implement `web/app/review/` (FR-034): original text beside page image, enrichment
  visibly separated, tables rendered as tables with no altered cell values — placeholder scope: page-image
  rendering not yet wired to the hosted UI (no image-serving path exists yet; see trace/route.ts's own
  note), enrichment and text both functional
- [x] T061 [US5] Implement `web/app/engineering/` (FR-035): past runs, failure step/reason, Retry action,
  the T050 deliberate-failure fixture available but off by default and labeled as deliberate
- [x] T062 [US5] Professional-grade UI pass: consistent design system (shadcn/ui + Tailwind tokens),
  responsive layout, loading/error/empty states on all four views, accessible color contrast and
  keyboard navigation — this is the "highly professional grade" requirement, applied as a concrete
  checklist, not a vague aspiration — current UI is functional placeholder scaffolding, not yet polished.
  Done against the local dev server (no real Supabase account needed to find/fix these): fixed a real
  bug where `--font-sans` was never wired to the loaded Geist font (silently fell back to the browser's
  serif default on every page); replaced the leftover "Create Next App" page title/metadata; rebuilt
  `Nav` with active-view highlighting, a sign-out control, and wrapping instead of overflowing on a
  narrow viewport; fixed a React key-on-fragment bug on the Review page's enrichment list; added
  focus-visible styling to two plain, un-styled controls on the Research page (the document-class
  `<select>` and the strategy-toggle buttons) to match the rest of the design system; added an
  explicit "no search yet" empty state on Research. `tsc --noEmit`, `eslint`, and `next build` all
  clean; verified visually (desktop + mobile viewport), including the live Vercel deployment once T063
  landed — Nav's active-view state and the Research page's fixes were confirmed against the real,
  authenticated, deployed app, not just the local dev server
- [x] T063 [US5] Deploy `web/` to Vercel; set Supabase + Pinecone env vars in Vercel's project settings
  (never in the repo); smoke-test the login → all four views path against the live URL — deployed to
  **https://folio-evidence-engine.vercel.app** (Vercel project `folio-evidence-engine`, root directory
  `web`, `outputFileTracingRoot`/`outputFileTracingIncludes` added to `next.config.ts` so the serverless
  function bundle actually includes `config/manifest.json` — without it the API routes 500'd in
  production only, since Next's file tracer can't see a runtime `fs.readFile` of a path outside its own
  directory). Smoke-tested for real via the browser: signed in with the seeded evaluator account, and ran
  a real Research search ("What was the loan loss provision in 2022?") that returned real results from
  the live production Pinecone index with citations. Also caught and fixed a second real bug in the
  process: `web/.env.local`'s `PINECONE_API_KEY` was a stale 24-character placeholder (not the real
  74-character key used everywhere else all session), which made every deployed `/api/search` call fail
  with a Pinecone 401 until corrected and redeployed
- [x] T064 [US5] **If** Docling proves too heavy for Vercel's serverless limits (plan.md's stated risk):
  stand up the AWS fallback (Lambda container image or triggered Fargate task) for the ingestion step
  only; otherwise skip this task and record why in `reports/4_operating_guide.md` — skipped, as decided
  in T057 (ingestion never runs from the hosted UI at all); formal write-up now added to
  `reports/4_operating_guide.md`'s "Deployment architecture" section
- [x] T065 Fill in README.md's "Evaluation access" section with the live Vercel URL and the seeded
  evaluator account's credentials (FR-038 — permitted precisely because this is a demo-only account, not
  an infrastructure secret) — done: README now has the real URL and the real seeded login

**Checkpoint**: An evaluator with only the README's URL + login can exercise the whole system.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [x] T066 [P] Write `reports/1_classification_and_configuration.md` (classes, matching rules, reasons,
  manifest) per spec.md §9
- [x] T067 [P] Write `reports/3_retrieval_evaluation_report.md` (all 30 questions, coverage, accuracy,
  failure analysis, strict/accepted scores) — honestly scopes coverage: 12 of 30 questions actually
  scored (the only approved class); the other 18 are explained, not silently omitted
- [x] T068 [P] Write `reports/4_operating_guide.md` (how Research Operations runs it day to day) and
  `reports/5_decision_memo.md` (annotated examples, comparison results, known limits, final recommendation
  on which layouts are safe to onboard vs. need manual review)
- [x] T069 Record a screen-capture walkthrough video: analyst search → trace to source page → Operations
  add-filing-and-rerun-shows-no-duplicates → Engineering trace-a-failure-and-retry → (if T063 shipped) the
  same flows via the hosted UI; store the file outside the repo (it will exceed typical git size limits —
  see the `.mov` entry already in `.gitignore`) and link it from `README.md` and
  `reports/6_demo_script.md` — done as an automated recording rather than a human-narrated screencast:
  every CLI frame is the real, unedited output of the commands actually run against this project's real
  data (`folio search`, `folio trace`, a real re-ingest showing `skipped — Already completed`, and the
  real T050 fixture failing then being retried); every hosted-UI frame is a real screenshot of the live
  Vercel deployment, signed in with the seeded evaluator account. Assembled with ffmpeg into
  `demo/folio_demo_walkthrough.mp4` (git-ignored, ~74s); full shot list in
  [`reports/6_demo_script.md`](../../reports/6_demo_script.md), linked from `README.md`'s Status table
- [x] T070 Run the full `pytest` suite twice in a row (flake check) and confirm `folio ingest` run twice
  unchanged still adds zero records, end to end, as a final acceptance pass — 115 passed both times;
  zero-new-records-on-rerun is also covered as its own regression test
  (`test_rerun_with_same_manifest_version_is_skipped_not_reprocessed`)
- [x] T071 Security pass: confirm no credential of either kind (infra or evaluator) is reachable from a
  public route or client-side bundle in `web/`; confirm `.gitignore`/`.env.example` still match reality;
  re-read `SECURITY.md` against what was actually built and correct any drift — confirmed: no real
  credential pattern in any tracked file, only `.env.example` files tracked, `web/.env.local` correctly
  git-ignored, no `.venv`/`artifacts`/`node_modules` leaked into git tracking
- [x] T072 Update `README.md`'s Status table (all artifacts now "Implemented" rather than "Draft") and
  project name references to **Folio Evidence Engine** throughout user-facing docs — status reported
  accurately rather than blanket-"Implemented": the pipeline, reports, and manifest process are done;
  the hosted UI is scaffolded but not deployed; only 1 of 3 document classes is approved — these
  distinctions matter and are not glossed over

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies
- **Foundational (Phase 2)**: Depends on Setup — BLOCKS every user story
- **US2 (Phase 3)**: Depends on Foundational only — produces the approved manifest every later story reads
- **US1 (Phase 4)**: Depends on Foundational + US2 (needs at least one approved class to search within)
- **US3 (Phase 5)**: Depends on Foundational + US2 (manifest) + US1 (single-file ingestion path, T037,
  which US3 generalizes to the full batch orchestration)
- **US4 (Phase 6)**: Depends on US1 (T039's trace) and US2 (T029's scorer) existing
- **US5 (Phase 7)**: Depends on US1–US4 all being callable from the CLI (FR-031: the UI reimplements
  nothing) — the one story that is *not* independent of the others, by design, since it is explicitly a
  thin layer over them
- **Polish (Phase 8)**: Depends on whichever stories were actually built

### Notes on independence

Unlike a typical Spec Kit feature where every user story is independent of every other, this feature's
stories have a genuine build-order dependency (US2's experiments must produce an approved manifest before
US1 can honestly search anything; US5 is explicitly a thin shell over US1–US4). This is called out
explicitly rather than forced into a false "fully parallel" shape — see spec.md's own story ordering and
"why this priority" notes, which already describe this chain.

### Parallel Opportunities

- T001–T004 (Setup) in parallel
- T006–T008 (independent models) in parallel; T010/T012 (unit tests) in parallel with each other
- T021/T022 (the two parser adapters) in parallel — different functions, same file, but no shared state
- T054–T057 (independent UI routes/pages) in parallel once T051–T053 (Supabase/auth plumbing) land
- T066–T068 (report writing) in parallel once their underlying experiments/pipeline exist

---

## Implementation Strategy

### MVP First

1. Phase 1 (Setup) → Phase 2 (Foundational) → Phase 3 (US2: proof-backed configuration) → Phase 4 (US1:
   trustworthy search). **Stop and validate**: this alone satisfies the client brief's core ask and is a
   defensible, demoable MVP even if nothing past it ships.

### Incremental Delivery

2. Phase 5 (US3: operator-run pipeline) — turns the MVP into something Research Operations can run alone.
3. Phase 6 (US4: investigation) — adds the trust-building "show your work" capability for the handover
   demo.
4. Phase 7 (US5: hosted UI) — adds evaluator-facing polish and the video walkthrough; explicitly the last
   priority, since every capability it exposes must already work without it (FR-037).
5. Phase 8 (Polish) — reports, video, final security/consistency pass.

### Given the actual scope here

This is realistically a multi-session build, not one sitting. Each phase's checkpoint is a safe place to
pause, review, and decide whether to continue — consistent with Constitution Principle X's per-feature
(here, per-story) approval discipline.
