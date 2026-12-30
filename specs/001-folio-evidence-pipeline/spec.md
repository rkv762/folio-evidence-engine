# Feature Specification: Folio Evidence Search & Ingestion Pipeline

**Feature Branch**: `001-folio-evidence-pipeline`

**Created**: 2026-12-29

**Status**: Approved — reviewed and given "go ahead" per the Spec-First workflow (Constitution Principle X); see `tasks.md`'s prerequisite line and `README.md`'s Status table

**Input**: Client brief + engagement pack for Project Folio (Marrow Street Research): build the path from
an incoming equity-research PDF to a searchable, source-traceable record in Pinecone, informed by
comparing parsing/chunking/enrichment approaches and scored against the supplied 30-question golden
dataset. Reviewed alongside a teammate's independent solution to the same brief
(`vijay-inner-compass/Project-folio`) for gaps; see the Cross-Check Notes at the end of this document.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Find evidence I can trust (Priority: P1)

An analyst (Asha) types a question and sees a small number of passages, each carrying enough context
(company, period, currency, unit, scope) to judge whether it answers the question, with a one-step path
to open the exact source page.

**Why this priority**: This is the entire reason Folio exists — the triggering incident was a correct
figure read as wrong because its year heading was missing. Every other story only matters if this one
works.

**Independent Test**: Load one classified filing, ask a question from the golden dataset about it, and
confirm the top-3 results collectively contain the needed value, period, unit, and scope, each with a
company/filename/page citation.

**Acceptance Scenarios**:

1. **Given** a filing with a two-page table (e.g., a metric whose column headings are on the prior page),
   **When** an analyst asks about that metric, **Then** the result includes the correct period/year
   alongside the value, not the value alone.
2. **Given** a question whose answer requires comparing the same line item across two reporting periods,
   **When** the analyst asks the question, **Then** both periods appear in the top-3 results with their
   values correctly paired.
3. **Given** any returned passage, **When** the analyst wants to verify it, **Then** they can identify the
   exact source document and physical PDF page in one step, without reopening the filing from scratch.

---

### User Story 2 - Choose the right configuration for each document type, with proof (Priority: P1)

An engineer (or the engineering lead reviewing the work) can see, for each class of document, which
parser and which chunking/enrichment approach was selected, and the comparative experiment that justifies
the choice — not an assumption.

**Why this priority**: The client's own acceptance test for the engagement is "why did you choose these
parsing and chunking rules" — this story is what makes every other story defensible rather than lucky.

**Independent Test**: Pick any document class in the configuration registry and trace its parser and
chunking choice back to a specific comparison run, with the losing alternative and the reason it lost.

**Acceptance Scenarios**:

1. **Given** at least two parsers run on the same representative pages, **When** their outputs are
   compared against the original page, **Then** at least two concrete failures are documented (lost
   value, wrong column, dropped sign, broken footnote link), each with an annotated example.
2. **Given** a documented parsing fix, **When** it is applied to a second, different page with the same
   failure pattern, **Then** the fix is shown to generalize (or its limits are documented).
3. **Given** three chunking strategies (a fixed-size baseline, a structure-aware strategy, and a third of
   the team's choosing) run on identical parsed input, **When** all 30 golden-dataset questions are
   scored against each, **Then** results are reported per strategy with at least one case where the
   choice of strategy changed the outcome.
4. **Given** a document that matches no known class or more than one, **When** it is classified,
   **Then** it is routed to human review with a plain-language reason instead of being forced into the
   nearest class.

---

### User Story 3 - Add a filing and run the pipeline without engineering help (Priority: P2)

Research Operations drops a new filing into a watched location and runs one command; the pipeline
classifies, parses, chunks, enriches, embeds, and stores it, and tells Operations what happened to it.

**Why this priority**: This is the production deliverable the client explicitly asked to be able to run
independently, but it depends on User Story 2's configuration choices already existing — it is not
meaningful before that story is proven.

**Independent Test**: With an approved configuration registry in place, add one PDF outside the original
10 to the inbox, run the single ingestion command, and confirm it is classified, processed, and confirmed
in Pinecone with no manual step.

**Acceptance Scenarios**:

1. **Given** a new, unclassified-before filing of a recognized class, **When** the pipeline runs, **Then**
   it is classified, its class's approved configuration is applied, and its records are confirmed present
   in the vector store.
2. **Given** a completed, successful run, **When** it is run again unchanged, **Then** every file is
   skipped and the total record count is identical (no duplicates).
3. **Given** a run that fails partway through (e.g., a transient store error), **When** the file is
   retried, **Then** processing resumes and completes without creating duplicate or orphaned records.
4. **Given** a filing whose layout matches no approved class, **When** the pipeline runs, **Then** it is
   marked "needs review" with a stated reason, and the run as a whole still completes for every other
   file.

---

### User Story 4 - Investigate why a result was wrong or missing (Priority: P2)

A reviewer or engineer can take a disappointing search result (or a known miss from evaluation) and trace
it back through its chunk, its parsed block, and its source page to find whether the cause was parsing,
chunking, enrichment, or retrieval.

**Why this priority**: The client explicitly asks the team to "demonstrate how you would investigate a
bad result" at the handover demo — this is a trust-building capability, not a nice-to-have.

**Independent Test**: Take one known miss from the golden-dataset evaluation, trace it through the
pipeline's stored artifacts, and assign it a single root cause.

**Acceptance Scenarios**:

1. **Given** a retrieval result a reviewer finds unsatisfactory, **When** they trace it, **Then** they can
   see the original source page image/text, the parsed block it came from, and the chunk and metadata
   that were embedded — each stage inspectable on its own.
2. **Given** a miss on the golden dataset, **When** it is investigated, **Then** it is assigned exactly
   one primary cause (parsing, chunking, enrichment, or search) rather than left unexplained.

---

### User Story 5 - Review the solution from a hosted page, without running anything locally (Priority: P3, optional)

An evaluator (or Research Operations, day-to-day) signs in to one hosted page, instead of a terminal or a
local checkout, to add a filing and run the pipeline, ask a research question, inspect a record's evidence
next to its source page, and see why a past run failed.

**Why this priority**: Not requested by the client brief, but it makes the pilot review and grading
easier: the evaluation team can access a running instance directly rather than cloning and running the
project themselves. It is additive: every capability it exposes must already exist as a command (User
Stories 1–4); the page is a thin, authenticated front end over them, never a second implementation of
pipeline logic.

**Independent Test**: With the pipeline already working from the command line, sign in to the hosted page
with the seeded evaluator account, run each of its four actions (add + ingest, search, review, inspect a
failure/retry), and confirm each produces the identical result the equivalent command would.

**Acceptance Scenarios**:

1. **Given** the page's Operations view, **When** a new PDF is added through it and the run is started,
   **Then** the file is saved into the same inbox location a command-line run would use, live output is
   shown, and the before/after record count confirms a rerun adds nothing.
2. **Given** the page's Research view, **When** an analyst types a question, **Then** the three results
   shown are identical to what `search` returns from the command line, each with company, year, unit,
   scope, and PDF page.
2a. **Given** the page's Research view and a question whose document class has more than one approved
   chunking strategy, **When** the evaluator selects a different strategy (or selects two to compare),
   **Then** the results shown switch to that strategy's namespace (or are shown side by side), each
   clearly labeled with which strategy produced it, and no result silently mixes chunks from different
   strategies.
3. **Given** the page's Review view, **When** a record is opened, **Then** its original source text is
   shown beside an image of its PDF page, with enrichment visibly separated from original text, and no
   table cell altered from what the filing states.
4. **Given** the page's Engineering view, **When** a past run's failed step is opened, **Then** the step
   and reason are shown, and a Retry re-runs the same underlying command shown beside the button.
5. **Given** the page is running, **When** inspected, **Then** it is reachable only after signing in with
   the one seeded evaluator account (no public sign-up), never stores or displays the Pinecone or Supabase
   service credential in the browser, runs only one triggered action at a time, and every command-line
   capability still works with the page absent entirely.

---

### Edge Cases

- A table that continues onto a second page: headings are carried forward only when an explicit set of
  continuation checks all pass (same column count/position, no new title, no conflicting year/entity/unit
  on the next page, same section); otherwise the row is kept but flagged with no invented heading.
- The same figure legitimately appears on more than one page of the same filing (e.g., in a summary and
  again in the detailed notes) — a correct answer citing a different-but-also-correct page must not be
  scored as wrong.
- A filing superseding an earlier one for the same company/period is treated as a new, separate document
  and flagged for a person to decide which is current — it is never silently merged or replaces the old
  record.
- A row's values don't sum to a stated subtotal in the source — this is flagged, never silently
  "corrected."
- A scanned page with no extractable text layer is routed to review, not guessed at.
- Two questions in the golden dataset require comparing figures across two different companies — a single
  similarity search may return results skewed toward one company; this is reported as a known limit of
  basic top-k search, not patched with filters (out of scope, see below).
- A duplicate file (same bytes, different filename) must not create duplicate records.
- A single malformed/corrupt PDF must fail only its own processing, never the whole batch run.

## Requirements *(mandatory)*

### Functional Requirements — Exploration & Classification

- **FR-001**: The team MUST inspect a representative subset of the 10 supplied filings and record how
  financial tables are structured, how headings/subheadings carry company/segment/scope, where reading
  order could change meaning, and which commentary passages explain which figures.
- **FR-002**: Before any index is built, the team MUST select at least 5 analyst questions (including at
  least one numeric comparison and one question about management's explanation) and record, per question,
  the smallest sufficient evidence and plausible-but-misleading lookalike passages.
- **FR-003**: The system MUST assign every filing to a document class from its content, never its
  filename, recording which signals matched.
- **FR-004**: A filing matching zero classes or more than one class MUST be routed to review with a
  stated reason, not forced into the nearest class.

### Functional Requirements — Parsing

- **FR-005**: The system MUST run at least two different parsers against the same representative pages
  and retain both outputs for comparison. **Decided for this project**: the two parsers are **Docling**
  (layout-model-based, local, MIT licensed) and **pdfplumber** (position-based text-layer extraction). They
  were chosen because they work on different principles and so are expected to fail on different page
  layouts — if both fail identically on a layout, that layout is a strong candidate for human review rather
  than a parsing fix. A third parser may be added later if the experiments show neither covers a layout
  well, but the pilot does not wait on that before proceeding.
- **FR-006**: The comparison MUST annotate at least two concrete parsing failures (e.g., lost value, wrong
  column alignment, dropped negative sign, broken footnote-to-value link) against the original page, and
  MUST show at least one fix verified to generalize to a second page.
- **FR-007**: The comparison MUST record extraction quality, processing time, and cost (where applicable)
  for each parser.
- **FR-008**: A default parser and a fallback parser MUST be named per document class, each pointing to
  the comparison that justifies it. Docling and pdfplumber (FR-005) are the only two candidates for this
  role in Phase 1; the per-class *default vs. fallback* assignment is still an experiment outcome, not
  decided here.
- **FR-009**: Parsed output MUST retain, per block: page number, block type, reading-order position,
  heading path, source parser, and any quality warning.
- **FR-010**: Table headings MUST be carried across a page break only when a defined set of continuation
  checks all pass; a carried heading MUST be marked as carried, with the page it came from.
- **FR-011**: The team MUST show at least one real case from the supplied filings where carrying a
  heading forward would be unsafe, and explain why.

### Functional Requirements — Chunking & Enrichment

- **FR-012**: The system MUST compare at least three chunking strategies on identical parsed input: a
  fixed-size/recursive baseline, a structure-aware strategy, and one additional strategy chosen by the
  team (e.g., semantic or parent-child).
- **FR-012a**: Every chunking strategy MUST be **context-preserving**: a chunk boundary MUST NOT separate
  a table's column headings/units from its data rows, MUST NOT split a sentence or bullet item across two
  chunks, and MUST NOT separate a figure from the heading/label that identifies what it is — if a
  strategy's normal boundary would do any of these, that strategy MUST extend the chunk (or carry the
  needed heading/unit forward per FR-010) rather than cut through it. This is a correctness requirement on
  every candidate strategy, not just the one eventually approved — a strategy that fails it on a
  representative case is a documented losing strategy (per FR-015), not a silently-chosen default.
- **FR-013**: Each chunking strategy MUST be compared both with and without enrichment (added labels such
  as company, period, currency, unit, section path, table title, column headings).
- **FR-014**: Original source text and added enrichment text MUST be stored in separate, clearly labeled
  fields — never merged into one undifferentiated blob.
- **FR-015**: For each strategy/enrichment combination, the system MUST record settings, resulting chunk
  count, token-size distribution, any truncation, processing time, and cost, **and the outcome of the
  context-preservation check (FR-012a) against at least the scenarios in FR-015a**.
- **FR-015a**: The context-preservation check MUST be run, per chunking strategy, against at least these
  scenarios (drawn from or modeled on the 10 supplied filings): (1) a table that continues across a page
  break; (2) a table whose column headings/units appear only once, above several row groups; (3) a
  multi-sentence bullet list where one bullet is long enough to approach the chunk-size limit; (4) a
  section heading immediately followed by a table with no intervening prose; (5) a footnote or unit
  disclosure (e.g., "$'000", "unaudited") positioned on a different page/line than the figures it
  qualifies; (6) a chunk-size boundary that would otherwise fall mid-sentence in a dense prose paragraph.
  Each scenario's pass/fail per strategy MUST be recorded in the parsing/chunking experiment report
  (FR-035, reports deliverable).
- **FR-016**: No text may be silently truncated by an embedding model's input limit — truncation MUST be
  detected and reported.

### Functional Requirements — Retrieval Evaluation

- **FR-017**: All 30 golden-dataset questions MUST be run against every experiment configuration using
  fixed similarity search (same embedding model, top-3, no filters/reranking). **Decided for this
  project**: the embedding model is **`llama-text-embed-v2`** (1,024 dimensions) for every experiment, on
  the grounds that several key financial tables in the supplied filings are estimated to run well beyond
  the ~507-token limit of smaller Pinecone-hosted models, which would force table-splitting before the
  chunking experiment even began. This is fixed across all experiments so that chunking/enrichment
  comparisons aren't confounded by also changing the embedding model; re-opening it requires rerunning
  every experiment (see FR-022 and the held-out-set check).
- **FR-018**: Results MUST be reported per experiment and per document class on: Hit Rate@3 (answerable
  questions), evidence completeness (do the top-3 results *together* contain every needed value, period,
  unit, and scope), and source accuracy (correct company/filename/page, including for cross-document
  questions).
- **FR-019**: The 5 unanswerable questions MUST be reviewed separately: any misleading top-3 result MUST
  be flagged, and the system MUST NOT be reported as "proving" an answer the corpus does not support.
- **FR-020**: Every miss or partial result MUST be traced to one primary cause: parsing, chunking,
  enrichment, or search.
- **FR-021**: Each experiment MUST run in its own isolated namespace/index so chunks from different
  experiments are never mixed during scoring.
- **FR-022**: An additional, held-out question set (beyond the 30 supplied) MUST be used as a final check
  before locking in a configuration, to guard against overfitting to the visible questions.

### Functional Requirements — Production Pipeline

- **FR-023**: A single command MUST discover new filings, classify them, select the class's approved
  configuration, parse, validate, chunk, enrich, embed, upsert, and verify — with no manual notebook step.
- **FR-024**: Processing rules per class MUST come from a versioned configuration registry (manifest); a
  class's configuration is usable in production only once marked approved, pointing to its justifying
  experiment.
- **FR-025**: Record IDs MUST be stable and deterministic (derived from document content and position),
  so the same input always yields the same IDs and reprocessing never creates duplicates.
- **FR-026**: Every run MUST report, per file: completed, skipped (already processed, unchanged), needs
  review, or failed — with a human-readable reason for the latter two.
- **FR-027**: A failed file MUST be safely retryable without manual cleanup; a file is marked complete
  only after its records are confirmed present in the vector store.
- **FR-028**: Raw source files, parsed output, chunks, configuration-registry versions, and run logs MUST
  be kept in separate, non-overwriting locations.
- **FR-029**: Credentials (Pinecone API key, etc.) MUST be supplied only via environment variables or a
  secret manager, never committed to the repository or written to logs.
- **FR-030**: A filing MUST NOT be sent to any hosted/third-party parsing or OCR service without explicit,
  recorded approval beforehand.

### Functional Requirements — Demo Viewer (optional, User Story 5)

- **FR-031**: Every action the page exposes MUST invoke the same underlying command/function User Stories
  1–4 define, and MUST show that command alongside the button — the page implements no pipeline logic of
  its own.
- **FR-032**: The Operations view MUST show the inbox's new files, a run action, live output during the
  run, and each filing's class, status, and record count; it MUST show the total record count before and
  after a run so an unchanged rerun is visibly shown to add zero records.
- **FR-033**: The Research view MUST show a question box and the top-three results in the order returned,
  each with company, year, unit, scope, PDF page, and any review flag.
- **FR-033a**: The Research view MUST let the evaluator pick which approved chunking strategy's namespace
  to search (e.g., recursive baseline vs. structure-aware vs. parent-child, per FR-012/FR-021) instead of
  always using the single production default, and MUST show which strategy produced the results on
  screen. This exposes the lab's own comparison (FR-015/FR-018) to the evaluator directly, rather than
  requiring them to read the written report to see why one strategy was chosen over another.
- **FR-033b**: When two or more strategies are available for the question's document class, the Research
  view MUST offer a side-by-side comparison showing the same question's top-3 results from each selected
  strategy at once, so the evaluator can see the difference a chunking choice makes without re-running the
  question manually for each one.
- **FR-034**: The Review view MUST show a record's original text beside an image of its PDF page, with
  original text and enrichment labels visibly distinct, and MUST render a table as a table with no cell
  value altered from the source.
- **FR-035**: The Engineering view MUST show past runs, each failure's step and reason, and a Retry action;
  a practice/deliberately-induced failure MUST be off by default and labeled as deliberate if enabled.
- **FR-036**: The page MUST run only one triggered action at a time, MUST require sign-in through exactly
  one seeded evaluator account (no public sign-up, no self-service account creation), and MUST NOT display
  or store the Pinecone API key, the Supabase service-role key, or any other infrastructure credential in
  the browser or client-side code.
- **FR-037**: Every capability in User Stories 1–4 MUST keep working with the hosted page unavailable —
  the page is strictly additive to the CLI, never the only way to use the pipeline.
- **FR-038**: The hosted page's own login credential (the seeded evaluator account) MAY be documented in
  `README.md` for the evaluation team's benefit, since it gates a non-production, read-mostly demo of
  public company-filing data — unlike infrastructure secrets (FR-029/FR-030), which MUST NOT appear there
  under any circumstance.

### Key Entities

- **Filing**: A source PDF; identified by a content hash (not filename), with a document class, page
  count, and ingestion status.
- **Document Class**: A named group of filings sharing a layout (e.g., full annual report vs. a financial
  extract), with matching rules, an approved/draft status, and a pointer to its justifying experiment.
- **Parsed Block**: One unit of a parser's output — text or table, with page number, reading-order
  position, heading path, block type, and any extraction-quality warning.
- **Chunk**: A retrieval unit built from one or more parsed blocks under a specific chunking strategy,
  holding original text and (separately) enrichment metadata.
- **Record**: What is actually stored in the vector store — a chunk's embedding plus its identity (stable
  ID, document, manifest/config version) and source (filename, page range, section, position).
- **Experiment**: One parsing/chunking/enrichment configuration run against the golden dataset (and the
  held-out set), with its own namespace, settings, and scores.
- **Configuration Registry (Manifest)**: The versioned mapping from document class to its approved
  parser, chunking strategy, enrichment rules, and validation rules, each traceable to its experiment.
- **Run**: One execution of the ingestion pipeline, with a log of per-file outcomes (completed / skipped /
  needs review / failed).

## Success Criteria *(mandatory)*

### Scoring methodology (fixed before any run, per Constitution Principle IX)

The golden dataset has 25 answerable and 5 deliberately unanswerable questions. Because some correct
evidence legitimately appears on more than one page of a filing (an edge case above), results are reported
on **two scores**, not one:

- **Strict-page score**: counts a question as covered only if the top-3 results include evidence on the
  golden dataset's own cited page(s).
- **Accepted-page score**: counts a question as covered if the top-3 results include evidence on the
  golden page(s) *or* on another page the team has separately reviewed and confirmed carries the same
  value, period, unit, and scope. This list of accepted extra pages is written down before scoring, not
  extended after seeing which pages a given experiment happened to return.

A rounded or approximated figure is not accepted when the question asks for an exact value.

### Measurable Outcomes

- **SC-001**: All 30 golden-dataset questions are scored against every experiment configuration, with
  results reported per document class, on both the strict-page and accepted-page scores above.
- **SC-002**: The selected configuration per class achieves **Hit Rate@3 ≥ 65% (strict-page)** and
  **evidence completeness ≥ 50% (strict-page)** on the 25 answerable questions, *and* outperforms the
  unenriched fixed-size baseline on evidence completeness — or the report explains the specific case where
  a target is missed.
  **Revision history**: originally set at Hit Rate@3 ≥ 92% / evidence completeness ≥ 80%, before any
  experiment had run, explicitly as provisional numbers to be revisited once real results existed. Seven
  real experiments against `mdna_extract` later (`experiments/04_evaluate/EVALUATION_FINDINGS.md`) — two
  chunk-size directions, an embedding-text enrichment, a different chunking shape (`parent_child`), a
  parser swap, and a targeted hybrid — the best single result found is Hit Rate@3 66.7% / evidence
  completeness 50.0% (pdfplumber + `structure_aware`/400), and no configuration tried cleared both
  metrics at once. Revised down to 65%/50%, just below that best real result, on 2026-12-30 with the
  user's explicit sign-off. **Not yet re-validated**: no experiment has yet run the "outperforms the
  unenriched fixed-size baseline" comparison this criterion also requires (plain `recursive` chunking,
  enrichment disabled) — that comparison, not just the numeric bar, is still required before any class's
  manifest entry can be promoted to `approved` per Constitution Principle IX.
- **SC-003**: 100% of records in the production index carry a filename, page range, and section — no
  record lacks source attribution.
- **SC-004**: Re-running the ingestion pipeline unchanged on an already-processed set of filings adds
  zero new or duplicate records.
- **SC-005**: A deliberately interrupted/failed run recovers via retry with zero duplicate or orphaned
  records.
- **SC-006**: A filing outside the original 10 is handled by the pipeline with no code change required —
  either correctly classified and processed, or routed to review with a clear, specific reason.
- **SC-007**: Every remaining evaluation miss has a documented, single root cause (not "unknown").
- **SC-008**: An analyst can go from a question to inspecting the three result passages to opening the
  cited source page in well under a minute, with no engineering assistance.
- **SC-009** (optional, User Story 5): The demo page runs all four of its views with no terminal needed
  after start-up, and every result it shows (record counts, search results, trace detail) is identical to
  what the equivalent command produces.
- **SC-010**: Every chunking strategy taken into the evaluation phase passes all six context-preservation
  scenarios in FR-015a, or its specific failure(s) are named in the parsing/chunking report rather than
  silently dropped — zero strategies are approved for production with an undocumented context-preservation
  failure.
- **SC-011** (optional, User Story 5): An evaluator can, from the Research view alone and without reading
  the written report, switch between every approved chunking strategy for a given document class (or
  compare two side by side) and see each strategy's own top-3 results for the same question.

## Assumptions

- The Phase 1 document set (10 filings, text and tables, no images) is representative enough to design a
  classification scheme and configurations that will extend to later filings of a similar nature; image-
  bearing filings are an explicitly later phase and out of scope here.
- Folio returns passages and citations only; it does not generate summaries, explanations, or answers on
  the analyst's behalf (see Out of Scope). This keeps the traceability guarantee in User Story 1 simple:
  every word shown to the analyst is either original source text or clearly labeled enrichment, never a
  model-generated claim.
- Basic Pinecone similarity search (single embedding, top-3, no metadata filters, no hybrid search, no
  reranking) is sufficient for the pilot's acceptance bar, per the engagement pack's explicit pilot
  boundary.
- "Page," wherever referenced for evidence and citation, means the physical PDF page counted from 1 (not
  a printed page number that may differ), so that "open the exact page" is unambiguous in a PDF viewer.
- A representative subset (not all 780 pages across all 10 filings) is sufficient for the exploration and
  parsing-comparison stories; the full set is processed once in the production-pipeline story.

## Out of Scope

- A chatbot interface or any generated (LLM-written) summaries or answers.
- Hybrid search, reranking, or metadata-filtered retrieval during scoring.
- Image understanding / OCR for scanned or image-only content (explicitly a later phase per the client).
- A multi-tenant, self-service, or production client-facing product. The hosted demo page (User Story 5)
  is single-tenant (one seeded evaluator account, no sign-up) and has no editing of records/settings — it
  is an evaluation/handover aid, not a product.
- Any workflow that edits, "corrects," or rounds a source figure.

## Cross-Check Notes (comparison with a teammate's independent solution)

Reviewed against `vijay-inner-compass/Project-folio` (a separate, independently built solution to the
same client brief) to check for gaps before implementation starts. Their approach is not reused as code or
text here — this spec and its constitution were authored independently — but the comparison changed two
things:

1. Added Constitution Principles VIII (Classify Before Configuring) and IX (Fair, Pre-Registered
   Experiments), and FR-003/FR-004/FR-021/FR-022 above, after noticing their solution treats document
   classification and fair-experiment isolation as first-class, explicit rules rather than leaving them
   implicit in "compare parsers/chunkers."
2. Added FR-030 (no third-party parsing service without approval) after noticing they explicitly called
   out that a hosted parser is also a data-egress decision for filings that may be commercially sensitive.
3. **Revised after your explicit direction**: this spec now also locks in Docling + pdfplumber as the two
   parsers (FR-005/FR-008) and `llama-text-embed-v2` as the fixed embedding model (FR-017) up front,
   rather than deferring them to `plan.md`. This matches their solution's choices, reusing their published
   rationale (table size vs. smaller models' token limits) where it was independently checkable against
   Pinecone's own published model limits, not taken on their word alone.
4. **Revised after your explicit direction**: User Story 5 (the optional demo page) and FR-031–037 are now
   in scope, structured the same way their solution did it (thin layer over existing commands, one tab per
   persona, local-only, no credential exposure) — again, independently specified here rather than copied.
5. **Revised after your explicit direction**: Success Criteria now carry provisional numeric targets
   (SC-002) and a strict-page/accepted-page dual-scoring methodology, matching the rationale in their
   solution that some correct evidence legitimately appears on more than one page.

Still **not** adopted, pending your review: their four proposed document classes and their specific
per-class signal rules (e.g., "£'000" for the UK/IFRS class) are not copied into this spec — FR-003/FR-004
describe the *requirement* to classify by content signal, but the actual classes and signals are still an
experiment outcome for `plan.md`/`tasks.md` to produce, since they depend on inspecting these specific 10
filings rather than being a general policy decision.

6. **Diverged from their solution, by your explicit direction**: their demo viewer is deliberately
   local-only, single machine, no login, no hosting for other people — a design choice stated in their
   own spec. This spec now goes the other way (FR-036/FR-038, User Story 5): a hosted, Vercel + Supabase
   evaluation UI with one seeded login, specifically so your evaluation team can access the running
   application without cloning the repo. This is a genuine scope expansion beyond the client brief's own
   pilot boundary, done because *your* evaluators, not Marrow Street Research, are the audience for this
   particular requirement.
