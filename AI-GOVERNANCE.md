# AI Governance — Folio Evidence Engine

Full rules live in [`.specify/memory/constitution.md`](.specify/memory/constitution.md) (the AI
Governance & Security Requirements section, and Principles I, II, VI, VIII, IX). This file is the
quick-reference version — what an analyst, reviewer, or auditor can rely on.

## What Folio is, and is not

Folio is a **retrieval** system: it returns original passages and their source citations. It does **not**
generate summaries, paraphrases, or answers. This boundary is deliberate — the moment a system starts
writing sentences on the analyst's behalf, "verify this passage" (easy, mechanical) becomes "verify this
synthesis" (hard, and exactly the kind of trust failure that motivated this project). Any future move
toward generation requires a constitution amendment, not a quiet feature addition.

## The traceability guarantee

Every passage Folio shows an analyst carries, at minimum: source document, physical page range, section,
and position in that source. An analyst must be able to open the exact source page in one step. No
passage is ever shown without this.

## No silent correction

The pipeline never changes, rounds, re-signs, or "repairs" a source figure. If an extraction is uncertain
(a garbled table, an ambiguous heading, a broken footnote link), it is flagged and surfaced to the
analyst — never silently cleaned up and presented as ordinary text.

## Evidence-based configuration, not vendor defaults

No parser, chunking strategy, or document class is adopted because it's popular or convenient. Each
configuration choice must point to the specific comparison experiment that justified it, for that
document class specifically — recorded in the versioned configuration registry (manifest).

## Fair evaluation

Every parsing/chunking/enrichment configuration is scored against the full 30-question golden dataset,
plus a held-out question set not used while tuning, before being approved for production use. Experiments
run in isolated namespaces so results are never cross-contaminated, and the scoring rubric is fixed before
results are seen.

## Auditability

Every record in the index is attributable to a specific pipeline run and configuration-registry version,
so a disputed answer can be traced back to exactly the code and data version that produced it (see User
Story 4 in the spec: "Investigate why a result was wrong or missing").

## Human accountability

The analyst remains responsible for the investment note. Folio supplies evidence; it never substitutes
for analyst or reviewer judgment.
