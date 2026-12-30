"""Unit tests for pipeline.py's single-document path — tasks.md T037/T041 (subset).

A fake PineconeStore stands in here so these run without credentials; a full real-Pinecone
round-trip is exercised separately (ingest_document called by hand against a live index, not part
of the automated suite that must run without secrets).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from folio.manifest import Manifest
from folio.pipeline import ingest_document, plan_ingest
from folio.run_history import RunHistory

FIXTURE = "tests/fixtures/medallion_p7.pdf"
# T050: a deterministic, deliberately-corrupt PDF (medallion_p7.pdf truncated to 500 bytes — a
# valid %PDF header followed by an incomplete body) so the "corrupt PDF fails only its own
# processing" edge case and investigation demos have a safe, repeatable trigger that doesn't
# depend on a real filing misbehaving on cue.
CORRUPT_FIXTURE = "tests/fixtures/corrupt_truncated.pdf"


@pytest.fixture(autouse=True)
def _isolate_originals_dir(tmp_path, monkeypatch):
    """T048's original-PDF archival must never write into the real project's artifacts/
    directory during tests."""
    monkeypatch.setattr("folio.pipeline.ORIGINALS_DIR", tmp_path / "originals")


class FakeStore:
    def __init__(self, *, fail_readback_for: set[str] | None = None):
        self._by_id: dict[str, object] = {}  # upsert overwrites by id, like real Pinecone
        self.deleted: list[str] = []
        self.namespace_used: str | None = None
        self._fail_readback_for = fail_readback_for or set()
        self.embedded_texts: list[str] = []

    @property
    def upserted(self) -> list:
        return list(self._by_id.values())

    def embed(self, texts, *, input_type="passage"):
        self.embedded_texts = list(texts)
        return [[0.1] * 1024 for _ in texts], []

    def upsert(self, records, *, namespace):
        self.namespace_used = namespace
        for r in records:
            self._by_id[r.id] = r

    def read_back(self, ids, *, namespace, max_wait_seconds=30):
        return {i for i in ids if i not in self._fail_readback_for}

    def delete(self, ids, *, namespace):
        self.deleted.extend(ids)
        for i in ids:
            self._by_id.pop(i, None)


def _manifest(
    tmp_path, *, status="approved", enrichment_enabled=True, version="1.0.0", path_name="manifest.json"
) -> Manifest:
    data = {
        "version": version,
        "classes": {
            "financial_extract": {
                "document_class": "financial_extract",
                "status": status,
                "parser": "docling",
                "chunking_strategy": "structure_aware",
                "enrichment_enabled": enrichment_enabled,
                "justifying_experiment": "experiments/04_evaluate/financial_extract.json"
                if status == "approved"
                else None,
                "namespace": "financial_extract_v1",
            }
        },
    }
    path = tmp_path / path_name
    path.write_text(json.dumps(data))
    return Manifest.load(path)


# pdfplumber merges words on this filing's encoding (documented in
# experiments/02_parse/PARSER_FINDINGS.md — "Dollarsinthousands" not "Dollars in thousands"), so
# these signals are chosen to survive that merge rather than assume spacing that won't be there.
_SIGNALS = {"financial_extract": ["foreclosure", "medallion"]}


def test_enrichment_disabled_leaves_chunks_without_enrichment_metadata(tmp_path):
    """SC-002's 'outperforms the unenriched fixed-size baseline' comparison needs this flag to
    actually turn enrichment off, not just exist unused on the manifest entry. `section` is
    structural attribution (SC-003), not an enrichment feature, so it must still be populated —
    only the analytical enrichment fields (company/period/unit/...) should be absent.
    """
    manifest = _manifest(tmp_path, enrichment_enabled=False)
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")

    result = ingest_document(
        FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS
    )

    assert result.outcome == "completed"
    assert all(r.section is not None for r in result.records)
    enrichment_keys = {"company", "period", "unit", "currency", "columns", "table_title"}
    for vector_record in store.upserted:
        assert not enrichment_keys & vector_record.metadata.keys()


def test_chunk_type_metadata_is_present_regardless_of_enrichment_enabled(tmp_path):
    """002-metadata-based-retrieval T004/FR-001/FR-002: chunk_type must exist whether or not full
    enrichment is on, and adding it must not change what text gets embedded."""
    enriched_store = FakeStore()
    unenriched_store = FakeStore()

    enriched_result = ingest_document(
        FIXTURE,
        manifest=_manifest(tmp_path, enrichment_enabled=True, path_name="enriched.json"),
        store=enriched_store,
        history=RunHistory(tmp_path / "enriched.db"),
        class_signals=_SIGNALS,
    )
    unenriched_result = ingest_document(
        FIXTURE,
        manifest=_manifest(tmp_path, enrichment_enabled=False, path_name="unenriched.json"),
        store=unenriched_store,
        history=RunHistory(tmp_path / "unenriched.db"),
        class_signals=_SIGNALS,
    )

    assert enriched_result.outcome == unenriched_result.outcome == "completed"
    for vector_record in enriched_store.upserted:
        assert vector_record.metadata["chunk_type"] in ("table", "narrative")
    for vector_record in unenriched_store.upserted:
        assert vector_record.metadata["chunk_type"] in ("table", "narrative")
    # FR-002: chunk_type must not alter what text is embedded -- same fixture, same chunking
    # strategy/max_tokens on both sides (only enrichment_enabled differs), so the embedded text
    # passed to store.embed() must be identical between the two runs.
    assert enriched_store.embedded_texts == unenriched_store.embedded_texts


def test_successful_ingest_marks_completed_and_writes_records(tmp_path):
    manifest = _manifest(tmp_path)
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")

    result = ingest_document(
        FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS
    )

    assert result.outcome == "completed"
    assert result.document_class == "financial_extract"
    assert result.record_count > 0
    assert store.namespace_used == "financial_extract_v1"
    assert history.latest_outcome(result.document_id)["outcome"] == "completed"


def test_successful_ingest_archives_the_original_pdf_for_later_trace_rendering(tmp_path):
    """T048/US4: `folio trace` renders a page image from here — the inbox copy may be gone by
    then."""
    manifest = _manifest(tmp_path)
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")
    originals_dir = tmp_path / "originals"

    result = ingest_document(
        FIXTURE,
        manifest=manifest,
        store=store,
        history=history,
        class_signals=_SIGNALS,
        originals_dir=originals_dir,
    )

    archived = originals_dir / f"{result.document_id}.pdf"
    assert archived.exists()
    assert archived.read_bytes() == Path(FIXTURE).read_bytes()


def test_unclassifiable_filing_is_needs_review_not_silently_defaulted(tmp_path):
    manifest = _manifest(tmp_path)
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")

    result = ingest_document(
        FIXTURE,
        manifest=manifest,
        store=store,
        history=history,
        class_signals={"unrelated_class": ["something that will not appear"]},
    )

    assert result.outcome == "needs_review"
    assert result.document_class is None
    assert store.upserted == []


def test_draft_manifest_entry_is_needs_review_not_used_for_production(tmp_path):
    manifest = _manifest(tmp_path, status="draft")
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")

    result = ingest_document(
        FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS
    )

    assert result.outcome == "needs_review"
    assert "draft" in result.reason.lower() or "approved" in result.reason.lower()
    assert store.upserted == []


def test_rerun_with_same_manifest_version_is_skipped_not_reprocessed(tmp_path):
    manifest = _manifest(tmp_path)
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")

    first = ingest_document(
        FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS
    )
    assert first.outcome == "completed"
    upserted_after_first_run = len(store.upserted)

    second = ingest_document(
        FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS
    )

    assert second.outcome == "skipped"
    assert len(store.upserted) == upserted_after_first_run  # nothing new written


def test_ingest_records_every_cited_page_for_the_page_image_sync_step(tmp_path):
    """folio sync's page-image upload (_sync_page_images) reads pages_by_document to know which
    pages to render -- a page must land there the moment a chunk actually cites it as evidence."""
    manifest = _manifest(tmp_path)
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")

    result = ingest_document(
        FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS
    )
    assert result.outcome == "completed"

    pages = history.all_pages()
    assert pages  # at least one page was recorded
    assert all(document_id == result.document_id for document_id, _page in pages)
    cited_pages = {page for _document_id, page in pages}
    expected_pages = {p for r in result.records for p in range(r.page_start, r.page_end + 1)}
    assert cited_pages == expected_pages


def test_rerun_after_a_skip_is_also_skipped_not_reprocessed(tmp_path):
    """A skip's own outcome becomes the latest one on record, so a check that only recognizes
    "completed" as already-done breaks on the *third* ingest: it sees "skipped" as latest, treats the
    file as not-yet-done, and fully reprocesses (re-embeds/re-upserts). Guard against that regression:
    skipping must still skip however many times the same file is re-ingested in a row."""
    manifest = _manifest(tmp_path)
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")

    first = ingest_document(
        FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS
    )
    assert first.outcome == "completed"

    second = ingest_document(
        FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS
    )
    assert second.outcome == "skipped"
    upserted_after_second_run = len(store.upserted)

    third = ingest_document(
        FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS
    )

    assert third.outcome == "skipped"
    assert len(store.upserted) == upserted_after_second_run  # still nothing new written


def test_manifest_version_bump_migrates_records_old_confirmed_delete_after_new(tmp_path):
    """T046: a version bump re-processes the file and the *old* version's records are deleted —
    only after the new version's are written and read-back confirmed, never before."""
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")

    manifest_v1 = _manifest(tmp_path, version="1.0.0", path_name="manifest_v1.json")
    first = ingest_document(
        FIXTURE, manifest=manifest_v1, store=store, history=history, class_signals=_SIGNALS
    )
    assert first.outcome == "completed"
    v1_record_ids = {r.record_id for r in first.records}

    manifest_v2 = _manifest(tmp_path, version="2.0.0", path_name="manifest_v2.json")
    second = ingest_document(
        FIXTURE, manifest=manifest_v2, store=store, history=history, class_signals=_SIGNALS
    )

    assert second.outcome == "completed"
    v2_record_ids = {r.record_id for r in second.records}
    assert v1_record_ids.isdisjoint(v2_record_ids)  # chunk_id includes manifest_version
    assert store.deleted == list(v1_record_ids) or set(store.deleted) == v1_record_ids
    remaining_ids = {r.id for r in store.upserted}
    assert remaining_ids == v2_record_ids  # old version's records are gone, new version's remain


def test_plan_ingest_reports_a_real_token_estimate_without_writing_anything(tmp_path):
    """T044: `folio ingest --dry-run` needs a real estimate, not a guess, but must touch no store."""
    manifest = _manifest(tmp_path)
    history = RunHistory(tmp_path / "history.db")

    plan = plan_ingest(FIXTURE, manifest=manifest, history=history, class_signals=_SIGNALS)

    assert plan.action == "ingest"
    assert plan.document_class == "financial_extract"
    assert plan.chunk_count > 0
    assert plan.estimated_tokens > 0
    assert history.all_latest_outcomes() == []  # dry-run never writes to run history


def test_plan_ingest_reports_skip_for_an_already_completed_filing(tmp_path):
    manifest = _manifest(tmp_path)
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")
    ingest_document(FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS)

    plan = plan_ingest(FIXTURE, manifest=manifest, history=history, class_signals=_SIGNALS)

    assert plan.action == "skip"


def test_corrupt_pdf_is_failed_not_an_uncaught_exception(tmp_path):
    """T050/edge case: a corrupt/unreadable file must fail only its own processing — classification
    runs pdfplumber on page 1 before any class is known, so this must be caught there too, not just
    in the parse/chunk/embed try block further down."""
    manifest = _manifest(tmp_path)
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")

    result = ingest_document(
        CORRUPT_FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS
    )

    assert result.outcome == "failed"
    assert result.reason
    assert history.all_latest_outcomes()[0]["outcome"] == "failed"


def test_corrupt_pdf_in_a_batch_does_not_stop_the_rest_of_the_batch(tmp_path):
    manifest = _manifest(tmp_path)
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")

    corrupt_result = ingest_document(
        CORRUPT_FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS
    )
    good_result = ingest_document(
        FIXTURE, manifest=manifest, store=store, history=history, class_signals=_SIGNALS
    )

    assert corrupt_result.outcome == "failed"
    assert good_result.outcome == "completed"


def test_nonexistent_file_is_failed_not_an_uncaught_exception(tmp_path):
    """A file that vanished between discovery and processing (or a bad path) must fail only
    itself — this is caught before document_id can even be computed from its bytes."""
    manifest = _manifest(tmp_path)
    store = FakeStore()
    history = RunHistory(tmp_path / "history.db")

    result = ingest_document(
        tmp_path / "does_not_exist.pdf",
        manifest=manifest,
        store=store,
        history=history,
        class_signals=_SIGNALS,
    )

    assert result.outcome == "failed"
    assert result.reason


def test_missing_read_back_confirmation_is_failed_not_completed(tmp_path):
    manifest = _manifest(tmp_path)
    history = RunHistory(tmp_path / "history.db")

    # First pass to learn real chunk ids, so we know which one to simulate as "missing".
    probe_store = FakeStore()
    probe_result = ingest_document(
        FIXTURE,
        manifest=manifest,
        store=probe_store,
        history=RunHistory(tmp_path / "probe.db"),
        class_signals=_SIGNALS,
    )
    missing_id = probe_result.records[0].record_id

    flaky_store = FakeStore(fail_readback_for={missing_id})
    result = ingest_document(
        FIXTURE, manifest=manifest, store=flaky_store, history=history, class_signals=_SIGNALS
    )

    assert result.outcome == "failed"
    assert "not confirmed present" in result.reason
    assert history.latest_outcome(result.document_id)["outcome"] == "failed"


def test_retry_after_a_failed_upsert_produces_no_duplicates_or_orphans(tmp_path):
    """T041(c)/SC-005: `folio retry`'s real path — the same store instance across a failed
    attempt and a later successful retry — must never leave duplicate or orphaned records."""
    manifest = _manifest(tmp_path)
    history = RunHistory(tmp_path / "history.db")
    flaky_store = FakeStore(fail_readback_for={"will-be-filled-in-below"})

    # First ingest: the upsert writes records, but read-back is simulated as failing for one id,
    # so the whole document is marked failed — the way a real transient Pinecone issue would.
    probe = ingest_document(
        FIXTURE, manifest=manifest, store=FakeStore(), history=RunHistory(tmp_path / "probe.db"),
        class_signals=_SIGNALS,
    )
    flaky_store._fail_readback_for = {probe.records[0].record_id}
    first = ingest_document(
        FIXTURE, manifest=manifest, store=flaky_store, history=history, class_signals=_SIGNALS
    )
    assert first.outcome == "failed"
    upserted_ids_after_failure = [r.id for r in flaky_store.upserted]

    # Retry (folio retry's own path): same store, now behaving normally.
    flaky_store._fail_readback_for = set()
    second = ingest_document(
        FIXTURE, manifest=manifest, store=flaky_store, history=history, class_signals=_SIGNALS
    )

    assert second.outcome == "completed"
    final_ids = [r.id for r in flaky_store.upserted]
    assert len(final_ids) == len(set(final_ids))  # no duplicates
    assert set(upserted_ids_after_failure) == set(final_ids)  # same deterministic ids, re-upserted
