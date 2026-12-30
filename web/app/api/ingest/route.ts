import { NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";

/**
 * T057's decision, made explicit here (plan.md §9 asked this be decided and documented at build
 * time): `folio ingest` is NOT live-triggered from the hosted UI. Docling is heavy (large model
 * weights, real CPU time per filing) and Vercel's serverless functions are the wrong place to run
 * it — this is also the risk T064 names for the ingestion step specifically. The Operations view
 * (T058) instead displays the result of runs triggered from the CLI/a scheduled job elsewhere
 * (reading the same mirrored Supabase tables /api/status reads), so this route only reports that
 * choice rather than silently doing nothing.
 */
export async function POST() {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) {
    return NextResponse.json({ error: "Not signed in." }, { status: 401 });
  }

  return NextResponse.json(
    {
      triggered: false,
      reason:
        "This hosted UI displays run results; it does not trigger `folio ingest` itself. Run " +
        "ingestion from the CLI or its own scheduled job — this view will show the result via " +
        "/api/status once Supabase's mirrored tables are updated.",
    },
    { status: 501 },
  );
}
