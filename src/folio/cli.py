"""The `folio` CLI — plan.md LLD §8. Every command here MUST stay a thin wrapper over a function in
another module (FR-031, once the hosted UI exists) — no pipeline logic belongs in this file itself.
"""

from __future__ import annotations

import json
from pathlib import Path

import typer
from dotenv import load_dotenv

from folio.display_text import reformat_display_text
from folio.evaluate import GOLDEN_DATASET_PATH, load_golden_dataset, run_experiment
from folio.manifest import Manifest
from folio.parse_pages import render_page_image
from folio.pipeline import ORIGINALS_DIR, ingest_document, plan_ingest
from folio.run_history import RunHistory
from folio.store import PineconeStore
from folio.sync_supabase import sync as sync_run_history

load_dotenv()

app = typer.Typer(help="Folio Evidence Engine — evidence-traceable search over equity-research filings.")

DEFAULT_MANIFEST_PATH = "config/manifest.json"
DEFAULT_CLASS_SIGNALS_PATH = "config/class_signals.json"
DEFAULT_INBOX_DIR = "inbox"
DEFAULT_HELD_OUT_PATH = "Questions/Folio_Held_Out_Dataset.csv"


def _load_class_signals(path: str = DEFAULT_CLASS_SIGNALS_PATH) -> dict[str, list[str]]:
    data = json.loads(Path(path).read_text())
    return data


def _build_store() -> PineconeStore:
    return PineconeStore()  # reads PINECONE_* from the environment (.env, loaded above)


@app.command()
def ingest(
    inbox: str = typer.Option(DEFAULT_INBOX_DIR, "--inbox", help="Directory of PDFs to discover."),
    manifest_path: str = typer.Option(DEFAULT_MANIFEST_PATH, "--manifest"),
    class_signals_path: str = typer.Option(DEFAULT_CLASS_SIGNALS_PATH, "--class-signals"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Report planned actions, write nothing."),
) -> None:
    """Discover new filings in inbox/, classify, parse, chunk, enrich, embed, upsert, verify. (FR-023)"""
    pdf_paths = sorted(Path(inbox).glob("*.pdf"))
    if not pdf_paths:
        typer.echo(f"No PDFs found in {inbox}/.")
        return

    manifest = Manifest.load(manifest_path)
    class_signals = _load_class_signals(class_signals_path)
    history = RunHistory()

    if dry_run:
        total_tokens = 0
        for path in pdf_paths:
            plan = plan_ingest(path, manifest=manifest, history=history, class_signals=class_signals)
            line = f"(--dry-run) {plan.filename}: {plan.action}"
            if plan.document_class:
                line += f" (class={plan.document_class})"
            if plan.action == "ingest":
                line += f" — {plan.chunk_count} chunk(s), ~{plan.estimated_tokens} tokens"
                total_tokens += plan.estimated_tokens
            if plan.reason:
                line += f" — {plan.reason}"
            typer.echo(line)
        typer.echo(f"(--dry-run) Total estimated tokens to embed: ~{total_tokens}")
        return

    store = _build_store()
    store.ensure_index()

    for path in pdf_paths:
        result = ingest_document(
            path, manifest=manifest, store=store, history=history, class_signals=class_signals
        )
        line = f"{result.filename}: {result.outcome}"
        if result.document_class:
            line += f" (class={result.document_class})"
        if result.outcome == "completed":
            line += f" — {result.record_count} record(s)"
        if result.reason:
            line += f" — {result.reason}"
        typer.echo(line)


@app.command()
def retry(
    inbox: str = typer.Option(DEFAULT_INBOX_DIR, "--inbox"),
    manifest_path: str = typer.Option(DEFAULT_MANIFEST_PATH, "--manifest"),
    class_signals_path: str = typer.Option(DEFAULT_CLASS_SIGNALS_PATH, "--class-signals"),
) -> None:
    """Retry every file whose latest outcome is `failed`. (FR-026/FR-027)"""
    history = RunHistory()
    failed_ids = set(history.failed_documents())
    if not failed_ids:
        typer.echo("Nothing to retry — no file's latest outcome is `failed`.")
        return

    manifest = Manifest.load(manifest_path)
    class_signals = _load_class_signals(class_signals_path)
    store = _build_store()
    inbox_paths = {p.name: p for p in Path(inbox).glob("*.pdf")}

    for row in history.all_latest_outcomes():
        if row["document_id"] not in failed_ids:
            continue
        path = inbox_paths.get(row["filename"])
        if path is None:
            typer.echo(f"{row['filename']}: failed previously but no longer found in {inbox}/ — skipping.")
            continue
        result = ingest_document(
            path, manifest=manifest, store=store, history=history, class_signals=class_signals
        )
        typer.echo(f"{result.filename}: retried — now {result.outcome}" + (f" — {result.reason}" if result.reason else ""))


@app.command()
def sync() -> None:
    """Mirror local run history into Supabase, so the hosted UI's Operations/Engineering views
    show real data (T051). One-way: SQLite stays the source of truth; this only pushes forward."""
    import os

    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        typer.echo("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set (see .env.example).")
        raise typer.Exit(code=1)

    result = sync_run_history(supabase_url=url, service_role_key=key)
    typer.echo(
        f"Synced {result.runs_synced} new run(s), {result.runs_finished_synced} finish update(s), "
        f"{result.file_outcomes_synced} file outcome(s), {result.record_ids_synced} record id(s), "
        f"{result.page_images_synced} page image(s)."
    )
    for error in result.errors:
        typer.echo(f"  warning: {error}")


@app.command()
def status() -> None:
    """Per-file outcome: completed / skipped / needs_review / failed, with reasons. (FR-026)"""
    history = RunHistory()
    rows = history.all_latest_outcomes()
    if not rows:
        typer.echo("No files have been processed yet — run `folio ingest` first.")
        return
    for row in rows:
        line = f"{row['filename']}: {row['outcome']}"
        if row["reason"]:
            line += f" — {row['reason']}"
        typer.echo(line)


@app.command()
def search(
    question: str,
    document_class: str = typer.Option(..., "--class", help="Which class's namespace to search."),
    strategy: str = typer.Option(None, "--strategy", help="Override the class's approved chunking strategy's namespace, if more than one is indexed."),
    manifest_path: str = typer.Option(DEFAULT_MANIFEST_PATH, "--manifest"),
    top_k: int = typer.Option(3, "--top-k"),
) -> None:
    """Top-3 cited passages for a question. (FR-017/FR-018, User Story 1)"""
    manifest = Manifest.load(manifest_path)
    try:
        entry = manifest.approved_entry(document_class)
    except Exception as exc:
        typer.echo(f"Cannot search {document_class!r}: {exc}")
        raise typer.Exit(code=1) from exc

    store = _build_store()
    vectors, _truncated = store.embed([question], input_type="query")
    namespace = entry.namespace or document_class
    results = store.search(vectors[0], namespace=namespace, top_k=top_k)
    if not results:
        typer.echo("No results.")
        return
    for r in results:
        meta = r["metadata"]
        typer.echo(
            f"[{r['score']:.3f}] {meta.get('filename')} p.{meta.get('page_start')}-{meta.get('page_end')}"
            f" ({meta.get('section', '')})"
        )
        typer.echo(f"  {reformat_display_text(meta.get('original_text', ''))[:200]}")


@app.command()
def trace(
    record_id: str,
    document_class: str = typer.Option(..., "--class", help="Which class's namespace to look in."),
    manifest_path: str = typer.Option(DEFAULT_MANIFEST_PATH, "--manifest"),
    render_image: bool = typer.Option(
        True, "--render-image/--no-render-image", help="Also render the source page as a PNG (T048)."
    ),
    render_dir: str = typer.Option("artifacts/trace_renders", "--render-dir"),
) -> None:
    """Resolve a record back to its chunk, parsed block ids, source page, and (T048, User Story 4)
    a rendered image of that source page — so a reviewer can inspect the actual layout, not just the
    text a parser extracted from it.
    """
    manifest = Manifest.load(manifest_path)
    try:
        entry = manifest.approved_entry(document_class)
    except Exception as exc:
        typer.echo(f"Cannot trace in {document_class!r}: {exc}")
        raise typer.Exit(code=1) from exc

    store = _build_store()
    namespace = entry.namespace or document_class
    record = store.fetch_one(record_id, namespace=namespace)
    if record is None:
        typer.echo(f"No record {record_id!r} found in namespace {namespace!r}.")
        raise typer.Exit(code=1)

    meta = record["metadata"]
    typer.echo(f"Record: {record_id}")
    typer.echo(
        f"Source: {meta.get('filename')} p.{meta.get('page_start')}-{meta.get('page_end')}"
        f" ({meta.get('section') or 'no section'})"
    )
    typer.echo(f"Chunking strategy: {meta.get('strategy', '')}")
    typer.echo(f"Parsed block ids: {meta.get('source_block_ids', '')}")
    enrichment_keys = ("company", "period", "unit", "currency", "columns", "table_title")
    enrichment_shown = {k: meta[k] for k in enrichment_keys if meta.get(k)}
    if enrichment_shown:
        typer.echo("Enrichment:")
        for k, v in enrichment_shown.items():
            typer.echo(f"  {k}: {v}")
    typer.echo("Chunk text:")
    typer.echo(reformat_display_text(meta.get("original_text", "")))

    if render_image:
        document_id = meta.get("document_id")
        page_start = meta.get("page_start")
        original_pdf = Path(ORIGINALS_DIR) / f"{document_id}.pdf" if document_id else None
        if not document_id or page_start is None:
            typer.echo(
                "\nNo page image: this record's metadata predates document_id/page tracking — "
                "re-ingest to pick it up."
            )
        elif not original_pdf.exists():
            typer.echo(
                f"\nNo page image: original PDF not archived at {original_pdf} — a filing ingested "
                "before T048 won't have one; re-ingest to archive it."
            )
        else:
            output_path = Path(render_dir) / f"{record_id}_p{page_start}.png"
            render_page_image(original_pdf, int(page_start), output_path=output_path)
            typer.echo(f"\nSource page image: {output_path}")


@app.command()
def evaluate(
    held_out: bool = typer.Option(
        False, "--held-out", help="Score against the held-out set (FR-022) instead of the golden one."
    ),
    document_class: str = typer.Option(
        None, "--class", help="Only this class, instead of every approved class in the manifest."
    ),
    retrieval_mode: str = typer.Option(
        "fixed",
        "--retrieval-mode",
        help=(
            "'fixed' (default, unchanged FR-017 behavior) or 'narrative_boosted' "
            "(002-metadata-based-retrieval's experimental narrative-vs-table fix)."
        ),
    ),
    manifest_path: str = typer.Option(DEFAULT_MANIFEST_PATH, "--manifest"),
    history_path: str = typer.Option("artifacts/run_history.db", "--history"),
) -> None:
    """Score each approved class's own completed filings against the golden (or held-out) question
    set (T049, FR-017-FR-022), reporting per-miss root cause (SC-007).
    """
    if retrieval_mode not in ("fixed", "narrative_boosted"):
        typer.echo(f"--retrieval-mode must be 'fixed' or 'narrative_boosted', got {retrieval_mode!r}.")
        raise typer.Exit(code=1)
    dataset_path = DEFAULT_HELD_OUT_PATH if held_out else GOLDEN_DATASET_PATH
    if not Path(dataset_path).exists():
        typer.echo(f"No dataset at {dataset_path!r} — nothing to score.")
        raise typer.Exit(code=1)
    questions = load_golden_dataset(dataset_path)

    manifest = Manifest.load(manifest_path)
    history = RunHistory(history_path)
    outcomes = history.all_latest_outcomes()

    classes_to_run = (
        [document_class] if document_class else list(manifest.classes.keys())
    )
    ran_any = False
    for name in classes_to_run:
        entry = manifest.classes.get(name)
        if entry is None or entry.status != "approved":
            if document_class:
                typer.echo(f"{name}: not approved — skipping.")
            continue
        # A "skipped" outcome means the file is already indexed under the current manifest
        # version (pipeline.py's idempotency check), not that it's missing from the store -- same
        # widening already applied there (see README's 2026-12-30 idempotency fix note). Excluding
        # it here would silently drop a fully-indexed filing's questions from evaluation.
        class_filenames = {
            o["filename"] for o in outcomes
            if o["outcome"] in ("completed", "skipped") and o["document_class"] == name
        }
        if not class_filenames:
            typer.echo(f"{name}: approved, but no completed filings in {history_path!r} — skipping.")
            continue

        store = _build_store()
        namespace = entry.namespace or name
        summary = run_experiment(
            questions,
            store=store,
            namespace=namespace,
            document_class_filter=class_filenames,
            retrieval_mode=retrieval_mode,
        )
        ran_any = True
        typer.echo(f"\n{name} ({namespace}), {summary.total_answerable} answerable question(s):")
        typer.echo(f"  Hit Rate@3 (strict):  {summary.hit_rate_at_3_strict:.1%}")
        typer.echo(f"  Hit Rate@3 (accepted): {summary.hit_rate_at_3_accepted:.1%}")
        typer.echo(f"  Evidence completeness: {summary.evidence_completeness_strict:.1%}")
        typer.echo(f"  Source accuracy:       {summary.source_accuracy:.1%}")
        misses = [s for s in summary.per_question if not s.strict_hit]
        if misses:
            typer.echo("  Misses (SC-007 root cause):")
            for m in misses:
                typer.echo(f"    {m.question_id}: {m.primary_miss_cause or 'unknown'}")

    if not ran_any:
        typer.echo("No approved class has completed filings to evaluate against.")


@app.command("manifest-status")
def manifest_status(path: str = DEFAULT_MANIFEST_PATH) -> None:
    """Show which document classes have an approved, proof-pointing manifest entry."""
    try:
        manifest = Manifest.load(path)
    except FileNotFoundError:
        typer.echo(f"No manifest yet at {path} — nothing is approved for production.")
        raise typer.Exit(code=1)
    for name, entry in manifest.classes.items():
        marker = "approved" if entry.status == "approved" else "draft (not usable in production)"
        typer.echo(f"{name}: {marker} — parser={entry.parser}, strategy={entry.chunking_strategy}")


if __name__ == "__main__":
    app()
