import { NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";
import { createAdminClient } from "@/lib/supabase/admin";

/**
 * T057: reads run state from Supabase's mirrored file_outcomes table (see
 * supabase/migrations/0001_run_history.sql) — one row per document, its most recent outcome,
 * mirroring `folio status` (src/folio/cli.py). Uses the admin client only to read past the
 * table's RLS-authenticated-only policy from a server context that already checked the session
 * itself above; it never reaches the browser.
 */
export async function GET() {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) {
    return NextResponse.json({ error: "Not signed in." }, { status: 401 });
  }

  const admin = createAdminClient();
  const { data, error } = await admin
    .from("file_outcomes")
    .select("document_id, filename, outcome, reason, manifest_version, document_class, recorded_at")
    .order("recorded_at", { ascending: false });

  if (error) {
    return NextResponse.json({ error: error.message }, { status: 502 });
  }

  // One row per document_id — its most recent outcome, same as RunHistory.all_latest_outcomes().
  const latestByDocument = new Map<string, (typeof data)[number]>();
  for (const row of data ?? []) {
    if (!latestByDocument.has(row.document_id)) {
      latestByDocument.set(row.document_id, row);
    }
  }

  return NextResponse.json({ rows: Array.from(latestByDocument.values()) });
}
