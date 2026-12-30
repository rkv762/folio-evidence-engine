-- T051: Postgres schema mirroring src/folio/run_history.py's SQLite tables, so the hosted UI
-- (Operations/Engineering views) can read run state without touching the pipeline's local
-- artifacts/run_history.db directly from a serverless function.
--
-- Sync path (decided here, per T051's own note): the pipeline keeps writing its local SQLite
-- as the source of truth for CLI use (folio status/retry/trace); a small sync step (not yet
-- built — see tasks.md) mirrors each run_history.db write into these tables so the hosted UI
-- stays read-only and never becomes a second writer of run state. This keeps FR-031 intact (the
-- UI reimplements nothing) while letting the UI be read-only against Postgres instead of needing
-- direct filesystem access to a SQLite file that only exists on whatever machine runs the
-- pipeline.
--
-- This file is NOT yet applied anywhere — no Supabase project exists for this scaffold. Apply it
-- with `supabase db push` (or paste into the SQL editor) once a real project is provisioned.

create table if not exists runs (
    run_id bigint generated always as identity primary key,
    started_at timestamptz not null,
    finished_at timestamptz
);

create table if not exists file_outcomes (
    id bigint generated always as identity primary key,
    run_id bigint not null references runs(run_id),
    document_id text not null,
    filename text not null,
    outcome text not null check (outcome in ('completed', 'skipped', 'needs_review', 'failed')),
    reason text,
    manifest_version text,
    document_class text,
    recorded_at timestamptz not null default now()
);

create index if not exists file_outcomes_document_id_idx on file_outcomes (document_id);
create index if not exists file_outcomes_recorded_at_idx on file_outcomes (recorded_at);

create table if not exists record_ids_by_document_version (
    document_id text not null,
    manifest_version text not null,
    record_id text not null,
    primary key (document_id, manifest_version, record_id)
);

-- Row Level Security: only a signed-in (any authenticated) user may read. There is exactly one
-- seeded evaluator account (T052) — this is not meant to distinguish between users, just to keep
-- this data unreachable without a session, matching FR-036's gate at the app layer.
alter table runs enable row level security;
alter table file_outcomes enable row level security;
alter table record_ids_by_document_version enable row level security;

create policy "authenticated read runs" on runs for select to authenticated using (true);
create policy "authenticated read file_outcomes" on file_outcomes for select to authenticated using (true);
create policy "authenticated read record_ids_by_document_version" on record_ids_by_document_version
    for select to authenticated using (true);

-- No insert/update/delete policies: only the service-role key (used by a future sync job, never
-- by the browser or the anon key) can write these tables.
