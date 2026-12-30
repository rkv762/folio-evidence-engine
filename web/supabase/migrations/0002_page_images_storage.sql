-- Follow-up to T060/FR-034: a private Storage bucket for page images rendered by `folio sync`
-- (src/folio/sync_supabase.py) from each ingested filing's archived original PDF
-- (src/folio/pipeline.py's ORIGINALS_DIR), so the hosted Review view can finally show "an image
-- of its PDF page" instead of `pageImageUrl` always being null (see app/api/trace/route.ts's
-- prior docstring on why it was deferred).
--
-- Private, not public: per the constitution's Security section, the pipeline's data is treated as
-- commercially sensitive research-desk activity, not to be exposed outside the research desk's
-- access boundary. The browser never talks to Storage directly -- the trace route (already behind
-- Supabase Auth, FR-036) generates a short-lived signed URL server-side with the service-role key,
-- the same key that is the only thing with write access to the run-history tables in
-- 0001_run_history.sql.
--
-- Objects are named deterministically ("{document_id}/p{page}.png"), so no new lookup table is
-- needed: the trace route derives the object path directly from the record's own
-- document_id/page_start metadata already returned by Pinecone.

insert into storage.buckets (id, name, public)
values ('page-images', 'page-images', false)
on conflict (id) do nothing;

-- No storage.objects RLS policies are added, by the same reasoning 0001 gives for its own tables:
-- only the service-role key ever touches this bucket (uploads from `folio sync`, signed-URL
-- creation from the trace route), and the service role bypasses RLS entirely. The anon and
-- authenticated keys are never used against this bucket.
