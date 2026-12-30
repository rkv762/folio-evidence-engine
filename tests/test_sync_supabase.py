"""Unit tests for sync_supabase.py (T051's sync job) — no network, no real Supabase project.

Simulates PostgREST with an in-memory fake (httpx.MockTransport) that mirrors the one behavior the
sync job actually depends on: POST returns the inserted row (with a Postgres-assigned identity
run_id), PATCH updates by match, and upsert POSTs don't duplicate on repeat calls with the same
conflict key.
"""

import json

import httpx
import pytest

from folio.run_history import RunHistory
from folio.sync_supabase import _SupabaseRest, sync


class FakeSupabase:
    """A minimal in-memory PostgREST stand-in, just accurate enough to test sync_supabase.py's
    own logic against — not a Supabase emulator."""

    def __init__(self):
        self.runs: list[dict] = []
        self.file_outcomes: list[dict] = []
        self.record_ids: list[dict] = []
        self._next_run_id = 1

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = json.loads(request.content) if request.content else None

        if path.endswith("/runs") and request.method == "POST":
            row = {**body, "run_id": self._next_run_id}
            self._next_run_id += 1
            self.runs.append(row)
            return httpx.Response(201, json=[row])

        if path.endswith("/runs") and request.method == "PATCH":
            run_id = int(request.url.params["run_id"].removeprefix("eq."))
            for row in self.runs:
                if row["run_id"] == run_id:
                    row.update(body)
            return httpx.Response(204)

        if path.endswith("/file_outcomes") and request.method == "POST":
            self.file_outcomes.append(body)
            return httpx.Response(201, json=[body])

        if path.endswith("/record_ids_by_document_version") and request.method == "POST":
            # Real PostgREST upsert: merge on the conflict key instead of duplicating.
            key_fields = request.url.params["on_conflict"].split(",")
            for new_row in body:
                key = tuple(new_row[k] for k in key_fields)
                existing = next(
                    (r for r in self.record_ids if tuple(r[k] for k in key_fields) == key), None
                )
                if existing is None:
                    self.record_ids.append(new_row)
            return httpx.Response(201, json=body)

        raise AssertionError(f"unexpected request: {request.method} {path}")


@pytest.fixture
def fake_supabase():
    return FakeSupabase()


@pytest.fixture
def rest(fake_supabase):
    client = httpx.Client(transport=httpx.MockTransport(fake_supabase.handler))
    return _SupabaseRest("https://example.supabase.co", "fake-service-role-key", client=client)


def test_sync_pushes_a_completed_run_and_its_outcome(tmp_path, fake_supabase, rest):
    db_path = tmp_path / "run_history.db"
    history = RunHistory(db_path)
    run_id = history.start_run()
    history.record_outcome(
        run_id=run_id,
        document_id="doc1",
        filename="a.pdf",
        outcome="completed",
        manifest_version="0.2.0",
        document_class="mdna_extract",
    )
    history.finish_run(run_id)

    result = sync(
        db_path=db_path,
        state_path=tmp_path / "state.json",
        supabase_url="https://example.supabase.co",
        service_role_key="fake",
        rest=rest,
    )

    assert result.runs_synced == 1
    assert result.file_outcomes_synced == 1
    assert not result.errors
    assert len(fake_supabase.runs) == 1
    assert fake_supabase.runs[0]["finished_at"] is not None
    assert fake_supabase.file_outcomes[0]["document_id"] == "doc1"
    assert fake_supabase.file_outcomes[0]["run_id"] == fake_supabase.runs[0]["run_id"]


def test_sync_is_idempotent_on_repeat_calls_with_nothing_new(tmp_path, fake_supabase, rest):
    db_path = tmp_path / "run_history.db"
    history = RunHistory(db_path)
    run_id = history.start_run()
    history.record_outcome(run_id=run_id, document_id="doc1", filename="a.pdf", outcome="completed")
    history.finish_run(run_id)

    state_path = tmp_path / "state.json"
    sync(db_path=db_path, state_path=state_path, supabase_url="u", service_role_key="k", rest=rest)
    second = sync(db_path=db_path, state_path=state_path, supabase_url="u", service_role_key="k", rest=rest)

    assert second.runs_synced == 0
    assert second.file_outcomes_synced == 0
    assert second.runs_finished_synced == 0
    assert len(fake_supabase.runs) == 1
    assert len(fake_supabase.file_outcomes) == 1


def test_sync_patches_finished_at_once_a_run_that_was_synced_while_open_completes(
    tmp_path, fake_supabase, rest
):
    db_path = tmp_path / "run_history.db"
    history = RunHistory(db_path)
    run_id = history.start_run()

    state_path = tmp_path / "state.json"
    first = sync(db_path=db_path, state_path=state_path, supabase_url="u", service_role_key="k", rest=rest)
    assert first.runs_synced == 1
    assert fake_supabase.runs[0]["finished_at"] is None

    history.finish_run(run_id)
    second = sync(db_path=db_path, state_path=state_path, supabase_url="u", service_role_key="k", rest=rest)

    assert second.runs_synced == 0
    assert second.runs_finished_synced == 1
    assert fake_supabase.runs[0]["finished_at"] is not None


def test_sync_pushes_two_runs_worth_of_outcomes_with_correct_run_mapping(tmp_path, fake_supabase, rest):
    db_path = tmp_path / "run_history.db"
    history = RunHistory(db_path)

    run1 = history.start_run()
    history.record_outcome(run_id=run1, document_id="doc1", filename="a.pdf", outcome="failed", reason="timeout")
    history.finish_run(run1)

    run2 = history.start_run()
    history.record_outcome(run_id=run2, document_id="doc2", filename="b.pdf", outcome="completed")
    history.finish_run(run2)

    sync(
        db_path=db_path,
        state_path=tmp_path / "state.json",
        supabase_url="u",
        service_role_key="k",
        rest=rest,
    )

    assert len(fake_supabase.runs) == 2
    outcomes_by_doc = {row["document_id"]: row for row in fake_supabase.file_outcomes}
    assert outcomes_by_doc["doc1"]["run_id"] != outcomes_by_doc["doc2"]["run_id"]
    assert outcomes_by_doc["doc1"]["reason"] == "timeout"


def test_sync_upserts_record_ids_without_duplicating_on_a_second_run(tmp_path, fake_supabase, rest):
    db_path = tmp_path / "run_history.db"
    history = RunHistory(db_path)
    history.save_record_ids("doc1", "0.2.0", ["doc1::p1::c0", "doc1::p1::c1"])

    state_path = tmp_path / "state.json"
    sync(db_path=db_path, state_path=state_path, supabase_url="u", service_role_key="k", rest=rest)
    sync(db_path=db_path, state_path=state_path, supabase_url="u", service_role_key="k", rest=rest)

    assert len(fake_supabase.record_ids) == 2


def test_sync_with_no_local_database_does_nothing(tmp_path, rest):
    result = sync(
        db_path=tmp_path / "does_not_exist.db",
        state_path=tmp_path / "state.json",
        supabase_url="u",
        service_role_key="k",
        rest=rest,
    )
    assert result.runs_synced == 0
    assert not result.errors
