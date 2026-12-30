"""SQLite run-history store — plan.md LLD §6/§9, T014.

Local, single-file, no server to operate — matches the pilot's single-operator target platform. Tracks
per-run and per-file outcomes so `folio status`/`folio retry` (cli.py) can report what happened without
re-deriving it from Pinecone.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

Outcome = Literal["completed", "skipped", "needs_review", "failed"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at REAL NOT NULL,
    finished_at REAL
);

CREATE TABLE IF NOT EXISTS file_outcomes (
    run_id INTEGER NOT NULL REFERENCES runs(run_id),
    document_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    outcome TEXT NOT NULL,
    reason TEXT,
    manifest_version TEXT,
    document_class TEXT,
    recorded_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS record_ids_by_document_version (
    document_id TEXT NOT NULL,
    manifest_version TEXT NOT NULL,
    record_id TEXT NOT NULL,
    PRIMARY KEY (document_id, manifest_version, record_id)
);

-- Every page actually cited as evidence by at least one chunk (not every page of the original
-- PDF) -- so `folio sync`'s page-image upload only ever renders/uploads a page once it has been
-- used as real evidence, matching the project's own evidence-traceability principle rather than
-- pre-rendering an entire filing speculatively.
CREATE TABLE IF NOT EXISTS pages_by_document (
    document_id TEXT NOT NULL,
    page INTEGER NOT NULL,
    PRIMARY KEY (document_id, page)
);
"""


class RunHistory:
    def __init__(self, db_path: Path | str = "artifacts/run_history.db") -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            # `document_class` was added after file_outcomes already existed for some callers;
            # CREATE TABLE IF NOT EXISTS alone won't add it to a pre-existing database file.
            existing_columns = {row[1] for row in conn.execute("PRAGMA table_info(file_outcomes)")}
            if "document_class" not in existing_columns:
                conn.execute("ALTER TABLE file_outcomes ADD COLUMN document_class TEXT")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def start_run(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("INSERT INTO runs (started_at) VALUES (?)", (time.time(),))
            return cur.lastrowid

    def finish_run(self, run_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE runs SET finished_at = ? WHERE run_id = ?", (time.time(), run_id)
            )

    def record_outcome(
        self,
        *,
        run_id: int,
        document_id: str,
        filename: str,
        outcome: Outcome,
        reason: str | None = None,
        manifest_version: str | None = None,
        document_class: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO file_outcomes "
                "(run_id, document_id, filename, outcome, reason, manifest_version, document_class, "
                "recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    document_id,
                    filename,
                    outcome,
                    reason,
                    manifest_version,
                    document_class,
                    time.time(),
                ),
            )

    def latest_outcome(self, document_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT outcome, reason, manifest_version, recorded_at, filename, document_class "
                "FROM file_outcomes WHERE document_id = ? ORDER BY recorded_at DESC LIMIT 1",
                (document_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "outcome": row[0],
            "reason": row[1],
            "manifest_version": row[2],
            "recorded_at": row[3],
            "filename": row[4],
            "document_class": row[5],
        }

    def failed_documents(self) -> list[str]:
        """Supports `folio retry`: only the documents whose *latest* outcome is `failed`."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT document_id FROM file_outcomes f1
                WHERE outcome = 'failed'
                AND recorded_at = (
                    SELECT MAX(recorded_at) FROM file_outcomes f2
                    WHERE f2.document_id = f1.document_id
                )
                """
            ).fetchall()
        return [r[0] for r in rows]

    def all_latest_outcomes(self) -> list[dict]:
        """Supports `folio status`: one row per document — its single most recent outcome."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT f1.document_id, f1.filename, f1.outcome, f1.reason, f1.manifest_version,
                       f1.document_class
                FROM file_outcomes f1
                WHERE f1.recorded_at = (
                    SELECT MAX(recorded_at) FROM file_outcomes f2
                    WHERE f2.document_id = f1.document_id
                )
                ORDER BY f1.filename
                """
            ).fetchall()
        return [
            {
                "document_id": r[0],
                "filename": r[1],
                "outcome": r[2],
                "reason": r[3],
                "manifest_version": r[4],
                "document_class": r[5],
            }
            for r in rows
        ]

    def record_ids_for(self, document_id: str, manifest_version: str) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT record_id FROM record_ids_by_document_version "
                "WHERE document_id = ? AND manifest_version = ?",
                (document_id, manifest_version),
            ).fetchall()
        return [r[0] for r in rows]

    def save_record_ids(
        self, document_id: str, manifest_version: str, record_ids: list[str]
    ) -> None:
        with self._connect() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO record_ids_by_document_version "
                "(document_id, manifest_version, record_id) VALUES (?, ?, ?)",
                [(document_id, manifest_version, rid) for rid in record_ids],
            )

    def save_pages(self, document_id: str, pages: Iterable[int]) -> None:
        with self._connect() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO pages_by_document (document_id, page) VALUES (?, ?)",
                [(document_id, page) for page in pages],
            )

    def all_pages(self) -> list[tuple[str, int]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT document_id, page FROM pages_by_document ORDER BY document_id, page"
            ).fetchall()
        return [(r[0], r[1]) for r in rows]
