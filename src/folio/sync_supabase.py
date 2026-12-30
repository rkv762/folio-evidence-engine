"""Mirrors `run_history.py`'s local SQLite run-history into Supabase Postgres — the sync job T051
flagged as its one still-open piece (`web/supabase/migrations/0001_run_history.sql`'s own docstring).
It also uploads page images to Supabase Storage so the hosted Review view can finally show "an
image of its PDF page" (FR-034) -- see `_sync_page_images` below.

The pipeline keeps SQLite as its source of truth (`folio status`/`retry`/`trace` never touch
Supabase); this is a one-way mirror, run explicitly (`folio sync`), not a second writer of run
state. Idempotent and resumable: re-running it after a partial failure or with nothing new to sync
is always safe — it only ever appends to Supabase, using a local watermark file to know what's
already been pushed, and re-pushes nothing it has confirmed Supabase already has.

Talks to Supabase over its REST API (PostgREST) with the service-role key, exactly as the
`runs`/`file_outcomes`/`record_ids_by_document_version` RLS policies require (no insert/update/
delete policies exist for the anon key — see the migration). No new database driver: this project
already depends on an HTTP client transitively; `httpx` is declared directly for this.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import httpx

from folio.parse_pages import render_page_image
from folio.pipeline import ORIGINALS_DIR
from folio.run_history import RunHistory

DEFAULT_DB_PATH = "artifacts/run_history.db"
DEFAULT_STATE_PATH = "artifacts/.supabase_sync_state.json"
PAGE_IMAGE_BUCKET = "page-images"


@dataclass
class SyncResult:
    runs_synced: int = 0
    runs_finished_synced: int = 0
    file_outcomes_synced: int = 0
    record_ids_synced: int = 0
    page_images_synced: int = 0
    errors: list[str] = field(default_factory=list)


def _to_iso(epoch_seconds: float | None) -> str | None:
    if epoch_seconds is None:
        return None
    return datetime.fromtimestamp(epoch_seconds, tz=UTC).isoformat()


class _SupabaseRest:
    """Thin wrapper over the handful of PostgREST calls this sync job needs."""

    def __init__(self, url: str, service_role_key: str, client: httpx.Client | None = None) -> None:
        self._base = f"{url.rstrip('/')}/rest/v1"
        self._headers = {
            "apikey": service_role_key,
            "Authorization": f"Bearer {service_role_key}",
            "Content-Type": "application/json",
        }
        self._client = client or httpx.Client(timeout=30.0)

    def insert_returning(self, table: str, row: dict) -> dict:
        resp = self._client.post(
            f"{self._base}/{table}",
            headers={**self._headers, "Prefer": "return=representation"},
            json=row,
        )
        resp.raise_for_status()
        return resp.json()[0]

    def insert(self, table: str, row: dict) -> None:
        resp = self._client.post(f"{self._base}/{table}", headers=self._headers, json=row)
        resp.raise_for_status()

    def patch(self, table: str, match: dict, row: dict) -> None:
        params = {k: f"eq.{v}" for k, v in match.items()}
        resp = self._client.patch(
            f"{self._base}/{table}", headers=self._headers, params=params, json=row
        )
        resp.raise_for_status()

    def upsert(self, table: str, rows: list[dict], on_conflict: str) -> None:
        if not rows:
            return
        resp = self._client.post(
            f"{self._base}/{table}",
            headers={**self._headers, "Prefer": "resolution=merge-duplicates"},
            params={"on_conflict": on_conflict},
            json=rows,
        )
        resp.raise_for_status()


class _SupabaseStorage:
    """Thin wrapper over the one Supabase Storage call this sync job needs: upload (with upsert,
    so a re-render after a partial failure harmlessly overwrites rather than erroring)."""

    def __init__(self, url: str, service_role_key: str, client: httpx.Client | None = None) -> None:
        self._base = f"{url.rstrip('/')}/storage/v1"
        self._headers = {"apikey": service_role_key, "Authorization": f"Bearer {service_role_key}"}
        self._client = client or httpx.Client(timeout=30.0)

    def upload(self, bucket: str, path: str, data: bytes, *, content_type: str) -> None:
        resp = self._client.post(
            f"{self._base}/object/{bucket}/{path}",
            headers={**self._headers, "Content-Type": content_type, "x-upsert": "true"},
            content=data,
        )
        resp.raise_for_status()


def _load_state(state_path: Path) -> dict:
    if not state_path.exists():
        return {"run_id_map": {}, "finished_synced_run_ids": [], "last_file_outcome_rowid": 0}
    return json.loads(state_path.read_text())


def _save_state(state_path: Path, state: dict) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2))


def sync(
    *,
    db_path: str | Path = DEFAULT_DB_PATH,
    state_path: str | Path = DEFAULT_STATE_PATH,
    supabase_url: str,
    service_role_key: str,
    originals_dir: str | Path = ORIGINALS_DIR,
    rest: _SupabaseRest | None = None,
    storage: _SupabaseStorage | None = None,
) -> SyncResult:
    """Pushes every local run-history row Supabase doesn't have yet. Safe to call repeatedly —
    nothing already confirmed synced (per the watermark file) is re-pushed.
    """
    db_path = Path(db_path)
    state_path = Path(state_path)
    result = SyncResult()
    if not db_path.exists():
        return result  # nothing ingested locally yet — not an error

    # Constructed (not used directly below) purely to run its schema migration against db_path —
    # sync_supabase.py otherwise opens its own raw connection, so a pages_by_document table added
    # after an older run_history.db was last written by `folio ingest` still gets created here.
    RunHistory(db_path)

    state = _load_state(state_path)
    api = rest or _SupabaseRest(supabase_url, service_role_key)
    store = storage or _SupabaseStorage(supabase_url, service_role_key)

    conn = sqlite3.connect(db_path)
    try:
        _sync_runs(conn, api, state, result)
        _sync_file_outcomes(conn, api, state, result)
        _sync_record_ids(conn, api, state, result)
        _sync_page_images(conn, store, Path(originals_dir), state, result)
    finally:
        conn.close()
        _save_state(state_path, state)

    return result


def _sync_runs(conn: sqlite3.Connection, api: _SupabaseRest, state: dict, result: SyncResult) -> None:
    run_id_map: dict[str, int] = state["run_id_map"]
    finished_synced: set[int] = set(state["finished_synced_run_ids"])

    rows = conn.execute("SELECT run_id, started_at, finished_at FROM runs ORDER BY run_id").fetchall()
    for local_run_id, started_at, finished_at in rows:
        local_key = str(local_run_id)
        if local_key not in run_id_map:
            remote = api.insert_returning(
                "runs", {"started_at": _to_iso(started_at), "finished_at": _to_iso(finished_at)}
            )
            run_id_map[local_key] = remote["run_id"]
            result.runs_synced += 1
            if finished_at is not None:
                finished_synced.add(local_run_id)
        elif finished_at is not None and local_run_id not in finished_synced:
            api.patch("runs", {"run_id": run_id_map[local_key]}, {"finished_at": _to_iso(finished_at)})
            finished_synced.add(local_run_id)
            result.runs_finished_synced += 1

    state["run_id_map"] = run_id_map
    state["finished_synced_run_ids"] = sorted(finished_synced)


def _sync_file_outcomes(
    conn: sqlite3.Connection, api: _SupabaseRest, state: dict, result: SyncResult
) -> None:
    run_id_map: dict[str, int] = state["run_id_map"]
    last_rowid: int = state["last_file_outcome_rowid"]

    rows = conn.execute(
        "SELECT rowid, run_id, document_id, filename, outcome, reason, manifest_version, "
        "document_class, recorded_at FROM file_outcomes WHERE rowid > ? ORDER BY rowid",
        (last_rowid,),
    ).fetchall()
    for rowid, local_run_id, document_id, filename, outcome, reason, manifest_version, document_class, recorded_at in rows:
        remote_run_id = run_id_map.get(str(local_run_id))
        if remote_run_id is None:
            result.errors.append(
                f"file_outcomes rowid={rowid}: run_id {local_run_id} has no synced Supabase run "
                "(runs sync must have failed earlier) — skipped, will retry next sync"
            )
            continue
        api.insert(
            "file_outcomes",
            {
                "run_id": remote_run_id,
                "document_id": document_id,
                "filename": filename,
                "outcome": outcome,
                "reason": reason,
                "manifest_version": manifest_version,
                "document_class": document_class,
                "recorded_at": _to_iso(recorded_at),
            },
        )
        last_rowid = rowid
        result.file_outcomes_synced += 1

    state["last_file_outcome_rowid"] = last_rowid


def _sync_record_ids(conn: sqlite3.Connection, api: _SupabaseRest, state: dict, result: SyncResult) -> None:
    rows = conn.execute(
        "SELECT document_id, manifest_version, record_id FROM record_ids_by_document_version"
    ).fetchall()
    batch = [
        {"document_id": d, "manifest_version": m, "record_id": r} for d, m, r in rows
    ]
    api.upsert("record_ids_by_document_version", batch, on_conflict="document_id,manifest_version,record_id")
    result.record_ids_synced = len(batch)


def _sync_page_images(
    conn: sqlite3.Connection,
    storage: _SupabaseStorage,
    originals_dir: Path,
    state: dict,
    result: SyncResult,
) -> None:
    """Uploads one PNG per (document_id, page) pair in `pages_by_document` that Storage doesn't
    have yet — deterministic object path (`{document_id}/p{page}.png`), so the hosted trace route
    can construct a signed URL straight from a record's own metadata, no lookup table needed on
    the Postgres side. A missing archived original (filing ingested before T048) is reported in
    `result.errors` and skipped, not raised — the rest of the sync still goes through.
    """
    synced: set[str] = set(state.get("synced_pages", []))
    rows = conn.execute("SELECT document_id, page FROM pages_by_document ORDER BY document_id, page").fetchall()

    for document_id, page in rows:
        key = f"{document_id}:{page}"
        if key in synced:
            continue
        original_pdf = originals_dir / f"{document_id}.pdf"
        if not original_pdf.exists():
            result.errors.append(
                f"page image {key}: original PDF not archived at {original_pdf} — a filing "
                "ingested before T048 won't have one; re-ingest to archive it"
            )
            continue
        with tempfile.TemporaryDirectory() as tmp:
            png_path = render_page_image(original_pdf, page, output_path=Path(tmp) / "page.png")
            storage.upload(
                PAGE_IMAGE_BUCKET,
                f"{document_id}/p{page}.png",
                png_path.read_bytes(),
                content_type="image/png",
            )
        synced.add(key)
        result.page_images_synced += 1

    state["synced_pages"] = sorted(synced)
