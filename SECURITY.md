# Security — Folio Evidence Engine

Full rules live in [`.specify/memory/constitution.md`](.specify/memory/constitution.md) (Principles V,
IX, X and the Security section). This file is the quick-reference version.

## Secrets

- Pinecone API keys and any other credential are supplied only via environment variables or a secret
  manager (e.g., a local `.env` that is git-ignored, or AWS Secrets Manager in a hosted deployment).
- Never commit a credential. Never print one to a log, a notebook cell, or a run report.
- A credential found in git history must be rotated immediately — removing it from history is not
  sufficient on its own, since it may already be compromised.

## Data handling

- Ingested filings are public company disclosures, not customer PII — but the fact that a given company
  is being researched, and when, is commercially sensitive to Marrow Street Research's clients. Treat the
  pipeline's inputs, logs, and Pinecone namespace as internal to the research desk; do not expose them
  outside that access boundary.
- A filing is never sent to a hosted/third-party parsing or OCR API without the project owner's prior,
  recorded approval — that decision moves data outside the team's own infrastructure.
- Analyst queries and retrieved results may be logged for debugging and audit, but never alongside a
  credential or secret.

## Untrusted input

- Every ingested PDF is untrusted input. A malformed, oversized, or adversarial file must fail only its
  own processing step — it must never crash the whole batch run or corrupt another file's records.
- A file is marked "complete" only after its records are confirmed present in the vector store, not merely
  after the upsert call returns.

## Retry & idempotency as a security property

- Stable, deterministic record IDs (Constitution Principle III) mean a retried or re-run ingestion cannot
  silently create duplicate or conflicting records — this is both a correctness and an integrity control.

## Reporting a concern

If you find a credential in the repository, a filing sent somewhere it shouldn't have been, or any other
security issue in this project, stop and tell the project owner before continuing — do not attempt a
silent fix.
