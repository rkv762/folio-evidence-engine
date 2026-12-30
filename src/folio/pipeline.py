"""Single-document ingestion path — tasks.md T037, plan.md LLD §6's run-state model at document scope.

classify → resolve the class's approved manifest entry → parse → chunk → enrich → embed → upsert →
read-back verify, with every outcome recorded in run_history.py. Full multi-file batch orchestration
(discover new filings, retry, dry-run) is a later task (T042/US3) — this is the single-file path US1
needs to prove search actually works end to end.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import pdfplumber

from .chunk import chunk as chunk_blocks
from .classify import classify_document
from .document import Chunk, ParsedBlock, Record, document_id_from_bytes
from .enrich import chunk_type, enrich_chunks
from .manifest import Manifest, ManifestNotApprovedError
from .parse_pages import parse
from .run_history import RunHistory
from .store import PineconeStore, VectorRecord, validate_records_complete

Outcome = Literal["completed", "skipped", "needs_review", "failed"]

# T048/US4: `folio trace` needs the original PDF bytes to render a source page image — the inbox copy
# is not a reliable place to find them later (it may be deleted/renamed after ingestion), so a
# successfully completed filing's bytes are archived here, keyed by content hash (stable regardless
# of filename) rather than by the inbox's own path.
ORIGINALS_DIR = Path("artifacts/originals")


@dataclass
class IngestResult:
    document_id: str
    filename: str
    outcome: Outcome
    reason: str | None = None
    document_class: str | None = None
    record_count: int = 0
    truncated_chunk_count: int = 0
    records: list[Record] = field(default_factory=list)


def _extract_text_for_classification(pdf_path: Path, *, max_pages: int = 1) -> str:
    """Classification only needs to know *what* a filing is, not a high-fidelity parse of it — a
    quick pdfplumber pass over page 1 is enough, and far cheaper than a full Docling/pdfplumber run
    before we even know which parser the class prefers.

    Page 1 only, not the first several pages: experiments/01_explore/DOCUMENT_CLASSES.md found that
    scanning several pages lets an early table of contents (which repeats every Item heading) or a
    filing's own cross-referencing prose ("...filed on Form 10-K with the U.S. Securities and
    Exchange Commission...") trigger a class's signal as a false positive. The cover-page/no-cover-
    page distinction this project's classes rely on only holds on page 1 itself.
    """
    with pdfplumber.open(str(pdf_path)) as pdf:
        pages = pdf.pages[:max_pages]
        return "\n".join((p.extract_text() or "") for p in pages)


@dataclass
class IngestPlan:
    filename: str
    action: Literal["ingest", "skip", "needs_review"]
    document_class: str | None = None
    reason: str | None = None
    chunk_count: int = 0
    estimated_tokens: int = 0


def plan_ingest(
    pdf_path: str | Path,
    *,
    manifest: Manifest,
    history: RunHistory,
    class_signals: dict[str, list[str]],
) -> IngestPlan:
    """T044: `folio ingest --dry-run` support — reports what a real run would do and its token
    estimate without parsing with the full fidelity (or writing anything) an actual ingest does.
    Runs the real classify → parse → chunk steps (so the estimate is real, not guessed) but never
    touches the store: no embed, no upsert, no run-history write, no originals archival.
    """
    pdf_path = Path(pdf_path)
    pdf_bytes = pdf_path.read_bytes()
    document_id = document_id_from_bytes(pdf_bytes)
    filename = pdf_path.name

    previous = history.latest_outcome(document_id)
    if (
        previous
        and previous["outcome"] in ("completed", "skipped")
        and previous["manifest_version"] == manifest.version
    ):
        return IngestPlan(
            filename=filename,
            action="skip",
            reason=f"Already completed under manifest version {manifest.version}.",
        )

    classification = classify_document(_extract_text_for_classification(pdf_path), class_signals)
    if classification.status == "needs_review":
        return IngestPlan(filename=filename, action="needs_review", reason=classification.reason)

    document_class = classification.document_class
    try:
        entry = manifest.approved_entry(document_class)
    except ManifestNotApprovedError as exc:
        return IngestPlan(
            filename=filename, action="needs_review", document_class=document_class, reason=str(exc)
        )

    blocks = parse(pdf_path, document_id, parser=entry.parser)
    chunks = chunk_blocks(
        blocks,
        strategy=entry.chunking_strategy,
        document_id=document_id,
        manifest_version=manifest.version,
        max_tokens=entry.max_tokens,
    )
    return IngestPlan(
        filename=filename,
        action="ingest",
        document_class=document_class,
        chunk_count=len(chunks),
        estimated_tokens=sum(c.token_count for c in chunks),
    )


def ingest_document(
    pdf_path: str | Path,
    *,
    manifest: Manifest,
    store: PineconeStore,
    history: RunHistory,
    class_signals: dict[str, list[str]],
    run_id: int | None = None,
    company: str | None = None,
    originals_dir: Path | str | None = None,
) -> IngestResult:
    pdf_path = Path(pdf_path)
    filename = pdf_path.name
    owns_run = run_id is None
    if owns_run:
        run_id = history.start_run()

    try:
        pdf_bytes = pdf_path.read_bytes()
        document_id = document_id_from_bytes(pdf_bytes)
    except Exception as exc:  # noqa: BLE001 — an unreadable file must fail only itself, not the batch
        result = IngestResult(
            document_id="",
            filename=filename,
            outcome="failed",
            reason=f"{type(exc).__name__}: {exc}",
        )
        history.record_outcome(
            run_id=run_id,
            document_id="",
            filename=filename,
            outcome="failed",
            reason=result.reason,
        )
        if owns_run:
            history.finish_run(run_id)
        return result

    def _finish(result: IngestResult) -> IngestResult:
        history.record_outcome(
            run_id=run_id,
            document_id=document_id,
            filename=filename,
            outcome=result.outcome,
            reason=result.reason,
            manifest_version=manifest.version if result.document_class else None,
            document_class=result.document_class,
        )
        if owns_run:
            history.finish_run(run_id)
        return result

    # FR-004/SC-004: a prior completed *or already-skipped* run under the *same* manifest version
    # means this file is already processed — skip it rather than re-embedding/re-upserting identical
    # content. "skipped" counts too (not just "completed"): otherwise a *second* repeat ingest would
    # re-process in full, since the first skip's own outcome — now the latest one on record — would
    # fail a "completed"-only check. document_class is carried forward from that prior run so _finish
    # still records a real manifest_version on this skip (its own gate needs a document_class), which
    # keeps the chain intact for any skip after this one too.
    previous = history.latest_outcome(document_id)
    if (
        previous
        and previous["outcome"] in ("completed", "skipped")
        and previous["manifest_version"] == manifest.version
    ):
        return _finish(
            IngestResult(
                document_id=document_id,
                filename=filename,
                outcome="skipped",
                reason=f"Already completed under manifest version {manifest.version}.",
                document_class=previous["document_class"],
            )
        )

    document_class: str | None = None
    try:
        classification = classify_document(
            _extract_text_for_classification(pdf_path), class_signals
        )
        if classification.status == "needs_review":
            return _finish(
                IngestResult(
                    document_id=document_id,
                    filename=filename,
                    outcome="needs_review",
                    reason=classification.reason,
                )
            )

        document_class = classification.document_class
        try:
            entry = manifest.approved_entry(document_class)
        except ManifestNotApprovedError as exc:
            return _finish(
                IngestResult(
                    document_id=document_id,
                    filename=filename,
                    outcome="needs_review",
                    document_class=document_class,
                    reason=str(exc),
                )
            )

        blocks: list[ParsedBlock] = parse(pdf_path, document_id, parser=entry.parser)
        chunks: list[Chunk] = chunk_blocks(
            blocks,
            strategy=entry.chunking_strategy,
            document_id=document_id,
            manifest_version=manifest.version,
            max_tokens=entry.max_tokens,
        )
        enriched = enrich_chunks(chunks, blocks, company=company) if entry.enrichment_enabled else chunks

        # Embeds the literal original_text, not an enrichment-prefixed version: see
        # contextualize_for_embedding's docstring in enrich.py for why that was tried and reverted
        # (experiments/04_evaluate/EVALUATION_FINDINGS.md run #3 — it measurably hurt retrieval).
        vectors, truncated_indices = store.embed([c.original_text for c in enriched])
        if truncated_indices:
            for i in truncated_indices:
                enriched[i] = enriched[i].model_copy(
                    update={
                        "review_flag": True,
                        "review_reason": (
                            f"{enriched[i].review_reason + ' ' if enriched[i].review_reason else ''}"
                            "Approximate token count exceeds the embedding model's input limit — "
                            "this chunk's embedding reflects a truncated version of its text (FR-016)."
                        ),
                    }
                )

        blocks_by_id = {b.block_id: b for b in blocks}
        records: list[Record] = []
        vector_records: list[VectorRecord] = []
        for c, vector in zip(enriched, vectors, strict=True):
            source_blocks = [blocks_by_id[bid] for bid in c.source_block_ids if bid in blocks_by_id]
            pages = [b.page for b in source_blocks] or [1]
            # SC-003: section comes from the parser's own heading_path, not from `enrichment` —
            # it's structural attribution the pipeline already has, not an enrichment feature, so
            # entry.enrichment_enabled=False (SC-002's unenriched-baseline comparison) must not
            # drop it.
            heading_paths = [tuple(b.heading_path) for b in source_blocks if b.heading_path]
            section = " > ".join(heading_paths[0]) if heading_paths else ""
            record = Record(
                record_id=c.chunk_id,
                document_id=document_id,
                manifest_version=manifest.version,
                filename=filename,
                page_start=min(pages),
                page_end=max(pages),
                section=section,
                position=len(records),
            )
            records.append(record)
            vector_records.append(
                VectorRecord(
                    id=c.chunk_id,
                    values=vector,
                    metadata={
                        "document_id": document_id,
                        "filename": filename,
                        "page_start": record.page_start,
                        "page_end": record.page_end,
                        "section": record.section,
                        "original_text": c.original_text,
                        "strategy": c.strategy,
                        "source_block_ids": ",".join(c.source_block_ids),
                        # 002-metadata-based-retrieval FR-001: computed unconditionally, not gated
                        # by entry.enrichment_enabled -- a structural fact, not an enrichment.
                        "chunk_type": chunk_type(c, blocks_by_id),
                        **c.enrichment,
                    },
                )
            )

        validate_records_complete(records)
        namespace = entry.namespace or document_class
        store.upsert(vector_records, namespace=namespace)

        found = store.read_back([r.record_id for r in records], namespace=namespace)
        missing = [r.record_id for r in records if r.record_id not in found]
        if missing:
            return _finish(
                IngestResult(
                    document_id=document_id,
                    filename=filename,
                    outcome="failed",
                    document_class=document_class,
                    reason=f"{len(missing)} record(s) not confirmed present after upsert — safe to retry.",
                )
            )

        history.save_record_ids(document_id, manifest.version, [r.record_id for r in records])
        # Only the pages actually cited as evidence by a chunk, not every page of the filing (see
        # pages_by_document's own schema comment) -- `folio sync` renders/uploads page images for
        # exactly this set.
        history.save_pages(document_id, {p for r in records for p in range(r.page_start, r.page_end + 1)})
        # T046: a prior manifest version's records are only ever deleted *after* the new version's
        # records are written and read-back confirmed above — never the reverse — so a failed or
        # interrupted migration leaves the document with its old (still-valid) records rather than
        # none. Assumes the class's namespace is stable across the version bump (true for an
        # in-place parser/chunking-strategy change, the expected case); a version bump that also
        # moves the class to a new namespace would orphan the old namespace's records here.
        if previous and previous["manifest_version"] and previous["manifest_version"] != manifest.version:
            stale_ids = history.record_ids_for(document_id, previous["manifest_version"])
            if stale_ids:
                store.delete(stale_ids, namespace=namespace)
        resolved_originals_dir = Path(originals_dir) if originals_dir is not None else ORIGINALS_DIR
        resolved_originals_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pdf_path, resolved_originals_dir / f"{document_id}.pdf")
        return _finish(
            IngestResult(
                document_id=document_id,
                filename=filename,
                outcome="completed",
                document_class=document_class,
                record_count=len(records),
                truncated_chunk_count=len(truncated_indices),
                records=records,
            )
        )
    except Exception as exc:  # noqa: BLE001 — a malformed/corrupt PDF must fail only this file
        return _finish(
            IngestResult(
                document_id=document_id,
                filename=filename,
                outcome="failed",
                document_class=document_class,
                reason=f"{type(exc).__name__}: {exc}",
            )
        )
