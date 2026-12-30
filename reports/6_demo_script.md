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

Runtime: ~59 seconds.

**Re-recorded 2026-12-30** (see "Why this was re-recorded" below) — same real-capture process, run
again now that the Postgres run-history sync and the display-only word-spacing fix have both landed.

## Walkthrough contents, in order

1. **Opening title.**
2. **Analyst search (CLI)** — `folio search "What was the loan loss provision in 2022?" --class
   mdna_extract --top-k 3`, showing three real top-3 results with filename/page/score.
3. **Trace to source (CLI)** — `folio trace <record-id> --class mdna_extract`, resolving the first
   search result back to its exact record id, source page, chunking strategy, and full chunk text —
   now readable prose ("Cash and cash equivalents", "Total stockholders' equity") rather than the raw
   pdfplumber output's glued-together words, since the display-only word-spacing fix now runs here too.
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
     citations, now cleanly spaced.
   - **Review** — tracing the same record back to its original text, now cleanly spaced.
   - **Operations** — live, showing real per-file ingestion outcomes and the "Read-only" labeling —
     the Postgres run-history sync (`folio sync`, tasks.md T051) now keeps this current; the "no runs
     recorded" gap the first recording showed is closed.
   - **Engineering** — the same T050 fixture, documented in the UI for an evaluator to run themselves,
     with its own "Read-only" labeling.
7. **Closing title** — repo link, live URL, and the honest headline numbers (66.7% golden-set /
   55.0% held-out Hit Rate@3), so the video's own last frame doesn't overstate what the system does.

## Why this was re-recorded

The original recording (2026-12-30 earlier the same day) was accurate when made, but two real fixes
landed afterward and made two of its frames stale: the Postgres run-history sync job shipped (closing
the "no runs recorded" gap the Operations frame had called out), and the `mdna_extract` word-spacing
display fix shipped (the Review frame and the CLI trace frame were still showing the old glued-together
raw text, e.g. `"resultof$1.0billionofloanoriginations..."`). Caught by actually extracting frames from
the old file and comparing them against the live app, not by assumption. The whole thing was redone
rather than patched in place, for the same reason it was built this way originally: every frame is
there to be verifiably real, and a spliced-in replacement frame wouldn't be.

## Reproducing it yourself

Every command above is real and runnable by anyone with their own `.env` configured (see README's
"Setting up credentials"). The hosted UI is live at the README's "Evaluation access" URL with the
seeded login documented there.
