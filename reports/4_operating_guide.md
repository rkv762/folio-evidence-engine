# Report 4: Operating Guide

**Covers**: spec.md §9 Deliverables ("how Research Operations runs it day to day"), tasks.md T068.
Source: [`src/folio/cli.py`](../src/folio/cli.py) — every command below is read directly from its
actual implementation, not described from memory.

This guide is written for **Research Operations**, not an engineer: it assumes no Python or Pinecone
knowledge beyond running a command and reading its output. Every command is a thin wrapper — none of
them contain their own logic (FR-031); they call the same functions the hosted UI (`web/`) calls, so
what you see here is what the hosted UI will show once it's deployed.

## Before you start

Three files need to exist and be correct, and you should never need to edit any of them by hand
during normal day-to-day use:

- `config/manifest.json` — which document classes are approved for production, and their chosen
  parser/chunking configuration. An engineer updates this file; Research Operations does not.
- `config/class_signals.json` — the text signals used to recognize each document class.
- `.env` — Pinecone credentials. Already set up; never edit or share this file.

## Adding new filings — the day-to-day loop

**1. Drop PDFs into the inbox.** By default, `folio ingest` looks in `inbox/` (override with
`--inbox <path>` if yours is elsewhere). You can drop in one filing or a whole batch — they're
processed independently; one bad file never stops the rest.

**2. Preview first, if you want to** (optional, writes nothing):

```bash
folio ingest --dry-run
```

This reports, per file, what *would* happen — `ingest` / `skip` / `needs_review` — plus a chunk count
and a rough token estimate for anything that would actually be ingested, and a total token estimate
across the batch. Nothing is written to Pinecone or anywhere else; it's safe to run as often as you
like.

**3. Run it for real:**

```bash
folio ingest
```

Each file reports one line: its outcome, which document class it was recognized as, and either its
final record count (success) or the reason it didn't complete. Four outcomes are possible:

| Outcome | Meaning | What you do |
|---|---|---|
| `completed` | Classified, processed, and its records are confirmed present in the vector store | Nothing — it's done |
| `skipped` | Already completed under the current manifest version — re-running the same file twice never creates duplicates | Nothing — this is expected if you run `ingest` again without adding new files |
| `needs_review` | Could not be classified with confidence (matched zero or more than one document class) | See "When a filing needs review," below |
| `failed` | Something genuinely went wrong partway through (e.g. a transient Pinecone error, or a corrupt/unreadable PDF) | Run `folio retry` (below) |

**A corrupt or unreadable file only fails itself** — the rest of the batch still completes. You'll
never see one bad PDF take down a whole `ingest` run.

## When a filing needs review

`needs_review` means the content didn't clearly match exactly one approved document class. The
reason is always stated plainly — e.g. "No document class's signals matched this filing's content,"
or "Filing matched more than one document class's signals." This is not an error to work around on
your own: it means either (a) the filing is a genuinely new layout an engineer needs to add a class
for, or (b) it's one of the two document classes that are still in draft (`us_sec_10k_filing`,
`uk_annual_report_accounts` — see Report 1) and not yet approved for production use. Either way,
bring it to an engineer rather than retrying it yourself — retrying won't change the outcome until
the underlying manifest or class-signal configuration changes.

## Checking on things

**What's the current state of everything that's been processed?**

```bash
folio status
```

One line per file: its most recent outcome and, if relevant, the reason. This reads the same local
run-history database every other command does — it's always accurate to the last `ingest`/`retry`
run.

**A file failed — can I just re-run it?**

```bash
folio retry
```

Retries every file whose latest outcome is `failed` — no need to name files individually. If a
previously-failed file is no longer in the inbox, it's reported and skipped rather than silently
ignored. Retrying is always safe: record IDs are deterministic, so a retry that succeeds overwrites
the same IDs rather than creating duplicates or orphaned records (verified by its own regression
test — see `tests/test_pipeline.py`).

**The hosted Operations/Engineering views show stale or missing run history — how do I update them?**

```bash
folio sync
```

Mirrors the local run-history database into Supabase (T051) so the hosted UI's Operations and
Engineering views show what `folio status` shows locally. One-way (SQLite stays the source of
truth — this never reads anything back), idempotent, and resumable: safe to run after every
`ingest`/`retry`, or to re-run if it's interrupted partway through. Needs `SUPABASE_URL` and
`SUPABASE_SERVICE_ROLE_KEY` in `.env` (see `.env.example`) — the service-role key, not the anon key,
since these tables have no insert/update/delete policy for anyone else.

**Which document classes are actually approved to search?**

```bash
folio manifest-status
```

Shows every class, whether it's `approved` or `draft (not usable in production)`, and its parser/
chunking configuration. As of this report, only `mdna_extract` is approved — see Report 1 for why.

## Searching and tracing — day-to-day analyst use

**Ask a question:**

```bash
folio search "What was Incyte's product royalty revenue in 2022?" --class mdna_extract
```

Returns the top-3 passages (fixed — no filters, no reranking, per FR-017), each with its similarity
score, filename, page range, and section, followed by a text preview. `--class` is required — you
must say which document class's filings to search (the pipeline never guesses). `--strategy` lets
you point at a specific indexed configuration's namespace if more than one has been indexed for a
class (rarely needed day-to-day).

**Inspect exactly where a result came from:**

```bash
folio trace <record-id> --class mdna_extract
```

Resolves a record id (shown in a `search` result, though not printed by default — ask an engineer if
you need the raw id) back to its original parsed block, page reference, and — with
`--render-image` — the actual rendered source page as a PNG, so you can see the page a result came
from with your own eyes, not just trust the extracted text.

**Score how well the system is doing:**

```bash
folio evaluate
```

Runs every approved class's own completed filings against the golden question set and reports
Hit Rate@3, evidence completeness, and source accuracy, plus the specific cause of every miss (never
left as "unknown"). This is how Report 3's numbers were produced — you can re-run it yourself at any
time to confirm current state. `--held-out` scores against a separate held-out question set instead —
20 questions, none from the golden set, written and run after `mdna_extract`'s approval
(`Questions/Folio_Held_Out_Dataset.csv`; see `EVALUATION_FINDINGS.md`'s "Held-out check" section). It
scores noticeably lower (55.0%) than the golden set's 66.7% — a real, documented gap, not a tuning
target to chase by editing the question set.

## Deployment architecture: why there is no AWS fallback (tasks.md T064)

plan.md names a risk worth tracking: Docling (the heavier of the two parsers) might prove too
resource-intensive for Vercel's serverless function limits, in which case the plan was to stand up an
AWS fallback (a Lambda container image or a triggered Fargate task) for the ingestion step only.

**That risk never materialized, because ingestion was never wired into the hosted UI at all** (see
T057's note): the hosted UI (`web/`) is read-only — it shows runs, search results, and traces that
were already produced by `folio ingest` run from a machine with Docling and Pinecone credentials
installed, the same way Research Operations runs it today per this guide. No code path on Vercel ever
calls Docling or the embedding model, so there is nothing for an AWS fallback to rescue.

This is a scope decision, not an oversight: FR-023 ("discover new filings in `inbox/`, classify,
parse, ... embed, upsert, verify") describes the pipeline's own behavior, and nothing in spec.md
requires that the *hosted UI specifically* be the thing that triggers it. If a future requirement does
ask the hosted UI to trigger ingestion directly, this decision should be revisited then — at that
point plan.md's original AWS-fallback risk becomes live again, since Vercel's serverless limits are a
real constraint for an on-demand Docling run.

## What Research Operations should never do

- Never hand-edit `config/manifest.json` or `config/class_signals.json` — a class only gets promoted
  from `draft` to `approved` after a real, recorded experiment backs it (Constitution Principle IX),
  and the loader actively refuses an `approved` entry with no such pointer.
- Never treat a `needs_review` outcome as something to force through — it exists specifically so an
  unrecognized layout gets a human's attention instead of being silently misclassified.
- Never delete or hand-edit `artifacts/run_history.db` — `folio status`/`folio retry` depend on it
  being accurate.
