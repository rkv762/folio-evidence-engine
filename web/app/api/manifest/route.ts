import { NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";
import { approvedClasses } from "@/lib/manifest";

/**
 * T055a: feeds the Research view's strategy picker (T059a). Never exposes a draft entry —
 * `approvedClasses()` already filters to status === "approved".
 */
export async function GET() {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) {
    return NextResponse.json({ error: "Not signed in." }, { status: 401 });
  }

  const classes = await approvedClasses();
  const payload = Object.fromEntries(
    Object.entries(classes).map(([name, entry]) => [
      name,
      {
        namespace: entry.namespace ?? name,
        chunkingStrategy: entry.chunking_strategy,
        parser: entry.parser,
      },
    ]),
  );
  return NextResponse.json({ classes: payload });
}
