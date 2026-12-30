<!--
Sync Impact Report
- Version change: 1.0.0 → 1.1.0
- Modified principles: none renamed
- Added principles: VIII. Classify Before Configuring, IX. Fair, Pre-Registered Experiments
- Added sections: none new top-level sections (Security section expanded with third-party
  data-egress rule)
- Removed sections: none
- Rationale for this amendment: reviewed a teammate's independent solution to the same brief
  (vijay-inner-compass/Project-folio) built from the same client materials. It surfaced two
  load-bearing practices our v1.0.0 draft left implicit: (a) documents must be grouped into
  classes by content signal, with an explicit "send to review" path when no class or more than
  one class matches, before any parsing/chunking choice is locked in; and (b) comparisons across
  parsing/chunking/enrichment experiments are only meaningful if run under isolated conditions
  (one variable changed at a time, separate namespaces, scoring rules fixed before results are
  seen). Both were consequences of Principle II but not stated as independent, testable rules, so
  they are promoted here. It also surfaced that filings must not be sent to a hosted/third-party
  parsing API without explicit approval, which is folded into the Security section as it is a data-
  egress control, not a new principle.
- Templates checked for alignment:
  - .specify/templates/spec-template.md — ✅ no conflicts (principles map to FR/NFR categories)
  - .specify/templates/plan-template.md — ✅ Constitution Check section can cite principles I–IX directly
  - .specify/templates/tasks-template.md — ✅ task categories (classification, parsing, chunking, eval,
    pipeline) align with Principles II, VIII, IX
  - .claude/skills/speckit-*/SKILL.md — ✅ no agent-specific references requiring updates
- Follow-up TODOs:
  - TODO(RATIFICATION_DATE): confirm with the FDE Academy client-engagement timeline if an earlier
    informal start date should be recorded instead of today's date.
-->

# Project Folio Constitution

## Core Principles

### I. Evidence Traceability (NON-NEGOTIABLE)
Every answer Folio returns to an analyst MUST be backed by a retrievable passage that names its
source document, page range, section, and position in that source. An answer MUST NOT be presented
without at least one such citation, and the UI/output path MUST make it possible to open the exact
source page in one step. This principle exists because the client incident that motivated Folio was
a misattributed figure (reversed year columns) accepted as fact under time pressure — the system's
entire value is collapsing "trust me" into "check it yourself in one click."

### II. Empirical Parsing & Chunking Decisions
No parsing library, chunking strategy, or document-structure assumption may be adopted by default or
by reputation alone. Each candidate MUST be run against the same representative pages and compared on
reading order, heading/table/footnote fidelity, and retrieval quality, with the comparison and its
losing alternatives recorded. A choice that cannot point to the experiment that justified it is not
permitted in the production pipeline. Rationale: the brief explicitly requires comparing at least two
parsers and three chunking strategies, and asks "why you chose these parsing and chunking rules" — the
answer must be evidence, not intuition.

### III. Idempotent, Auditable Pipeline (NON-NEGOTIABLE)
The ingestion pipeline (discover → parse → chunk → enrich → embed → upsert) MUST be safe to re-run
unchanged on the same input without creating duplicate records: every record gets a stable, deterministic
ID derived from its source and position. Every run MUST produce a log showing which files succeeded,
which were skipped, and which failed, and a failed file MUST be retryable without manual cleanup.
Rationale: Research Operations runs this pipeline without an engineer present; it must never need a human
to notice or undo a duplicate.

### IV. Separation of Concerns in Storage
Raw source files, parsed output, chunks, and run logs MUST be kept in physically or logically distinct
locations, never overwritten in place and never commingled in one blob. This makes every pipeline stage
independently inspectable and replayable (e.g., re-chunking without re-parsing) and is a precondition for
Principle II's experiments and Principle III's auditability.

### V. Credential & Secret Hygiene (NON-NEGOTIABLE)
No API key, Pinecone credential, or other secret may ever be committed to the repository, printed to a
log, or embedded in a notebook. Secrets are supplied only via environment variables or a secret manager
and are referenced by name in code and docs. Any commit found to contain a credential requires immediate
rotation of that credential, not just history cleanup.

### VI. Human-in-the-Loop for Uncertain Extractions
A chunk whose parsing or extraction confidence is low (e.g., a garbled table, an ambiguous reading order,
a footnote that could not be anchored to its claim) MUST be flagged in its own metadata rather than
silently indexed as if it were clean prose. The retrieval layer MUST surface that flag to the analyst so
they know to consult the original filing instead of trusting the passage at face value. Folio assists an
analyst's judgment; it never substitutes for it.

*(Numbering note: there is no Principle VII. This file has only ever existed in this repository as its
current v1.1.0 text — no earlier commit records a v1.0.0 draft — so there is no recoverable history of
whether VII was once assigned and later folded elsewhere, or simply never used. Principles VIII–X are
cited by number in 20+ other places across specs, reports, and source code (`src/folio/classify.py`,
`src/folio/manifest.py`), so renumbering them down to close the gap carries more risk of introducing a
real inconsistency than leaving a cosmetic one. Left as-is rather than guessed at.)*

### VIII. Classify Before Configuring
Every ingested document MUST be assigned to a document class from its content (structural and textual
signals — e.g., statement headings, regulatory form markers, recurring section titles), never from its
filename. A document matching no class, or more than one, MUST be routed to human review instead of
forced into the nearest class. Parsing, chunking, and enrichment configurations are chosen per class, not
globally: the brief does not ask for one universal "best" configuration, it asks which configuration fits
which layout. A class's configuration is usable in production only once it can cite the experiment
(Principle II) that justified it for that class specifically.

### IX. Fair, Pre-Registered Experiments
A comparison between parsers, chunking strategies, or enrichment approaches is only valid evidence if the
comparison itself is fair: one variable changes at a time while everything else (embedding model, top-k,
similarity search) is held fixed; each experiment's output lives in its own isolated namespace/index so
results are never contaminated by a different experiment's chunks; and the scoring rubric is written down
before results are seen, not adjusted afterward to favor a preferred outcome. Losing alternatives and
misses are reported alongside winners, with a stated cause, not omitted. Because the 30-question golden
dataset is small, an additional held-out question set MUST be used as a final check so configuration
choices are not just overfit to the visible questions.

### X. Spec-First Development (NON-NEGOTIABLE)
No application code, test, migration, or infrastructure change is written for a feature until that
feature's spec and plan have been reviewed and explicitly approved. Approval is granted per feature;
approving one phase (e.g., parsing experiments) does not approve the next (e.g., production pipeline).
If implementation reveals the spec was wrong or incomplete, work stops, the spec change is proposed, and
work resumes only after re-approval.

## AI Governance & Security Requirements

**AI governance.** Folio is a retrieval system, not a generation/summarization system, for Phase 1: it
returns passages and citations, it does not paraphrase or draw conclusions on the analyst's behalf. Any
future move toward generated summaries requires an explicit constitution amendment, because it changes
the traceability guarantee in Principle I from "verify this passage" to "verify this synthesis." Every
retrieval run and the chunking/parsing configuration that produced its index MUST be attributable to a
specific pipeline run ID, so a disputed answer can be traced back to the exact code and data version that
produced it. Evaluation against the golden dataset (or an equivalent held-out set) is required before any
parsing/chunking/embedding configuration change is promoted to the configuration Research Operations runs
in production.

**Security.** Documents ingested are public company filings and research extracts — not customer PII —
but the pipeline, its logs, and its Pinecone namespace are still treated as containing commercially
sensitive research-desk activity (which companies are being researched, and when) and MUST NOT be
exposed outside the research desk's access boundary. Analyst queries and retrieved results are logged
for debugging and audit but MUST NOT be logged alongside any credential or secret (Principle V). Ingested
files are treated as untrusted input: a malformed or adversarial PDF must fail a single file's processing
without crashing the pipeline or corrupting other files' records. Filings MUST NOT be sent to a hosted or
third-party parsing/OCR service (i.e., processing leaves the team's own machine or infrastructure) without
explicit, recorded approval from the project owner first — a parser choice is also a data-egress decision,
and the default assumption is that it is not approved.

## Development Workflow & Quality Gates

Project Folio is specified as a single feature with prioritized, independently testable user stories
(evidence-backed search being P1, with classification/experimentation, operator-run ingestion, and
investigation/trace support as supporting stories) rather than one spec per brief phase, because the
phases are sequential stages of one deliverable, not independent features a user could adopt separately.
Each user story still gets its own approval checkpoint under Principle X before the code implementing it
is written: approving the P1 evidence-search story does not itself approve the ingestion-pipeline story.
A story is not "done" until: (a) its comparison/evaluation artifacts exist and are reviewable (Principles
II, VIII, IX — golden-dataset scoring, per-class justification, fair experiment conditions), (b) its
pipeline behavior has been demonstrated idempotent where applicable (Principle III, "run twice, no
duplicates"), and (c) its outputs respect the storage separation and credential rules (Principles IV–V).
The handover demo (unfamiliar PDF added live, pipeline re-run unchanged, a real analyst question traced to
its source page) is the acceptance test for the ingestion-pipeline story specifically, not a substitute
for the per-story gates above.

## Governance

This constitution supersedes any ad hoc practice for Project Folio. Amendments are made by editing this
file via the constitution workflow, which records a Sync Impact Report of what changed and why; a
version bump follows semantic versioning (MAJOR for removing or redefining a principle, MINOR for adding
a principle or materially expanding one, PATCH for wording/clarity fixes). Every spec and plan produced
for this project MUST include a short section confirming it does not violate any principle above, or
explaining and justifying the specific deviation. Compliance is reviewed at the end of each phase
alongside that phase's quality gates.

**Version**: 1.1.0 | **Ratified**: 2026-12-29 | **Last Amended**: 2026-12-29
