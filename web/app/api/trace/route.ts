import { NextRequest, NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";
import { createAdminClient } from "@/lib/supabase/admin";
import { approvedEntry } from "@/lib/manifest";
import { getPineconeClient } from "@/lib/pinecone";
import { reformatDisplayText } from "@/lib/display-text";

const PAGE_IMAGE_BUCKET = "page-images";
const SIGNED_URL_TTL_SECONDS = 300;

/**
 * T056: mirrors `folio trace <record-id>` (src/folio/cli.py). Page-image rendering (T048's
 * pypdfium2 render) happens on the pipeline side, via `folio sync` -- not here: this route only
 * asks Supabase Storage for a short-lived signed URL to an object `folio sync` already uploaded
 * (src/folio/sync_supabase.py's `_sync_page_images`), at the deterministic path
 * "{document_id}/p{page_start}.png". A record predating that sync step, or one whose original PDF
 * was never archived, simply has no object there yet -- createSignedUrl then errors, and
 * pageImageUrl is null rather than the whole trace failing.
 */
async function resolvePageImageUrl(documentId: unknown, pageStart: unknown): Promise<string | null> {
  if (typeof documentId !== "string" || !documentId || typeof pageStart !== "number") {
    return null;
  }
  const admin = createAdminClient();
  const { data, error } = await admin.storage
    .from(PAGE_IMAGE_BUCKET)
    .createSignedUrl(`${documentId}/p${pageStart}.png`, SIGNED_URL_TTL_SECONDS);
  if (error || !data) {
    return null;
  }
  return data.signedUrl;
}
export async function GET(request: NextRequest) {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) {
    return NextResponse.json({ error: "Not signed in." }, { status: 401 });
  }

  const recordId = request.nextUrl.searchParams.get("recordId");
  const documentClass = request.nextUrl.searchParams.get("documentClass");
  if (!recordId || !documentClass) {
    return NextResponse.json(
      { error: "recordId and documentClass query params are both required." },
      { status: 400 },
    );
  }

  const entry = await approvedEntry(documentClass);
  if (!entry) {
    return NextResponse.json(
      { error: `${documentClass} is not an approved document class.` },
      { status: 400 },
    );
  }
  const namespace = entry.namespace ?? documentClass;

  const pinecone = getPineconeClient();
  const index = pinecone.index(process.env.PINECONE_INDEX_NAME ?? "folio");
  const fetchResult = await index.namespace(namespace).fetch({ ids: [recordId] });
  const record = fetchResult.records?.[recordId];
  if (!record) {
    return NextResponse.json({ error: `No record ${recordId} in ${namespace}.` }, { status: 404 });
  }

  const meta = (record.metadata ?? {}) as Record<string, unknown>;
  return NextResponse.json({
    recordId,
    filename: meta.filename ?? null,
    pageStart: meta.page_start ?? null,
    pageEnd: meta.page_end ?? null,
    section: meta.section ?? null,
    strategy: meta.strategy ?? null,
    sourceBlockIds: typeof meta.source_block_ids === "string" ? meta.source_block_ids.split(",") : [],
    originalText: reformatDisplayText(String(meta.original_text ?? "")),
    enrichment: Object.fromEntries(
      Object.entries(meta).filter(
        ([k]) =>
          ![
            "filename",
            "page_start",
            "page_end",
            "section",
            "strategy",
            "source_block_ids",
            "original_text",
            "document_id",
          ].includes(k),
      ),
    ),
    pageImageUrl: await resolvePageImageUrl(meta.document_id, meta.page_start),
  });
}
