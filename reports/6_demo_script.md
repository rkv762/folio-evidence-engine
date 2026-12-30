# Report 6: Demo Script (tasks.md T069)

**Covers**: the screen-capture walkthrough video referenced from `README.md`.

## What the video is, and isn't

This is not a human-narrated live screencast. It's an automated recording: every CLI frame is the
*real, unedited output* of the commands shown, captured by actually running them against this
project's real data; every hosted-UI frame is a *real browser screenshot* of the live deployment at
https://folio-evidence-engine.vercel.app, signed in with the seeded evaluator account. The frames are
assembled into an MP4 with captions and timing, not staged or re-created after the fact. Nothing shown
is a mockup. The file is stored outside the repo (`demo/folio_demo_walkthrough.mp4`, git-ignored —
`*.mp4` was already in `.gitignore` before this task) per this task's own instruction, since a repo is
the wrong place for binary media like this.

Runtime: ~74 seconds.

## Walkthrough contents, in order

1. **Opening title.**
2. **Analyst search (CLI)** — `folio search "What was the loan loss provision in 2022?" --class
   mdna_extract --top-k 3`, showing two real top-3 results with filename/page/score.
3. **Trace to source (CLI)** — `folio trace <record-id> --class mdna_extract`, resolving the first
   search result back to its exact record id, source page, chunking strategy, and full chunk text.
4. **Operations: re-ingest shows no duplicates (CLI)** — copying an already-completed filing
   (`BCB_Bancorp_...pdf`) back into `inbox/` and running `folio ingest` again: the real output is
   `skipped — Already completed under manifest version 0.2.0`, demonstrating the idempotency guarantee
   FR requires (and `tests/test_pipeline.py` already regression-tests).
5. **Engineering: a failure, investigated and retried (CLI)** — ingesting the T050 deliberate-failure
   fixture (`tests/fixtures/corrupt_truncated.pdf`), which fails with a named, specific reason
   (`PdfminerException: Unexpected EOF`), then `folio retry` on the same inbox, which fails again —
   deterministically, by design, since the fixture exists to prove the retry path surfaces a clear
   reason rather than crashing or hiding the failure, not to prove every retry succeeds.
6. **The same flows, live — the hosted UI**: five real screenshots of the deployed app, signed in as
   the evaluator —
   - **Login** — the real sign-in screen.
   - **Research** — the same question, against the same production Pinecone index, with the same
     citations.
   - **Review** — tracing the same record back to its original text.
   - **Operations** — live, but currently showing "no runs recorded" — this is the one named, open gap:
     the Postgres run-history sync job (tasks.md T051's own remaining piece) isn't built yet, so this
     view can't show real ingestion history until it is. Not hidden; captioned on-screen.
   - **Engineering** — the same T050 fixture, documented in the UI for an evaluator to run themselves.
7. **Closing title** — repo link, live URL, and the honest headline numbers (66.7% golden-set /
   55.0% held-out Hit Rate@3), so the video's own last frame doesn't overstate what the system does.

## Reproducing it yourself

Every command above is real and runnable by anyone with their own `.env` configured (see README's
"Setting up credentials"). The hosted UI is live at the README's "Evaluation access" URL with the
seeded login documented there.
