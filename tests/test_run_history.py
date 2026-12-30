"""Unit tests for run_history.py — tasks.md T014."""

from folio.run_history import RunHistory


def test_latest_outcome_reflects_most_recent_record(tmp_path):
    history = RunHistory(tmp_path / "test.db")
    run1 = history.start_run()
    history.record_outcome(
        run_id=run1, document_id="doc1", filename="a.pdf", outcome="failed", reason="timeout"
    )
    history.finish_run(run1)

    run2 = history.start_run()
    history.record_outcome(run_id=run2, document_id="doc1", filename="a.pdf", outcome="completed")
    history.finish_run(run2)

    latest = history.latest_outcome("doc1")
    assert latest["outcome"] == "completed"


def test_document_class_is_persisted_and_readable_back(tmp_path):
    """`folio evaluate` needs to know which class each completed filing belongs to."""
    history = RunHistory(tmp_path / "test.db")
    run = history.start_run()
    history.record_outcome(
        run_id=run,
        document_id="doc1",
        filename="a.pdf",
        outcome="completed",
        manifest_version="1.0.0",
        document_class="mdna_extract",
    )
    history.finish_run(run)

    assert history.latest_outcome("doc1")["document_class"] == "mdna_extract"
    all_rows = history.all_latest_outcomes()
    assert all_rows[0]["document_class"] == "mdna_extract"


def test_document_class_column_is_added_to_a_database_created_before_it_existed(tmp_path):
    """Regression: CREATE TABLE IF NOT EXISTS alone doesn't add a column to a pre-existing file."""
    import sqlite3

    db_path = tmp_path / "old.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE runs (run_id INTEGER PRIMARY KEY AUTOINCREMENT, started_at REAL NOT NULL,
            finished_at REAL);
        CREATE TABLE file_outcomes (run_id INTEGER NOT NULL, document_id TEXT NOT NULL,
            filename TEXT NOT NULL, outcome TEXT NOT NULL, reason TEXT, manifest_version TEXT,
            recorded_at REAL NOT NULL);
        """
    )
    conn.commit()
    conn.close()

    history = RunHistory(db_path)  # must not raise, and must add the missing column
    run = history.start_run()
    history.record_outcome(
        run_id=run, document_id="doc1", filename="a.pdf", outcome="completed",
        document_class="mdna_extract",
    )

    assert history.latest_outcome("doc1")["document_class"] == "mdna_extract"


def test_failed_documents_only_lists_currently_failed_not_since_fixed(tmp_path):
    history = RunHistory(tmp_path / "test.db")
    run1 = history.start_run()
    history.record_outcome(run_id=run1, document_id="doc1", filename="a.pdf", outcome="failed")
    history.record_outcome(run_id=run1, document_id="doc2", filename="b.pdf", outcome="failed")

    run2 = history.start_run()
    history.record_outcome(run_id=run2, document_id="doc1", filename="a.pdf", outcome="completed")

    assert history.failed_documents() == ["doc2"]


def test_record_ids_are_idempotent_to_insert_twice(tmp_path):
    history = RunHistory(tmp_path / "test.db")
    history.save_record_ids("doc1", "1.0.0", ["r1", "r2"])
    history.save_record_ids("doc1", "1.0.0", ["r1", "r2"])  # simulate a safe rerun

    assert sorted(history.record_ids_for("doc1", "1.0.0")) == ["r1", "r2"]


def test_pages_are_idempotent_to_insert_twice_and_dedupe_across_documents(tmp_path):
    history = RunHistory(tmp_path / "test.db")
    history.save_pages("doc1", [3, 4, 4])  # a duplicate within one call, e.g. a 2-page chunk
    history.save_pages("doc1", {3, 4})  # simulate a safe rerun (e.g. a later "skipped" ingest)
    history.save_pages("doc2", {1})

    assert sorted(history.all_pages()) == [("doc1", 3), ("doc1", 4), ("doc2", 1)]
