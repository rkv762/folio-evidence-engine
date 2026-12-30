import { NextRequest, NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";
import { approvedEntry } from "@/lib/manifest";
import { getPineconeClient } from "@/lib/pinecone";
import { reformatDisplayText } from "@/lib/display-text";

/**
 * T056: mirrors `folio trace <record-id>` (src/folio/cli.py). Page-image rendering (T048's
 * pypdfium2 render, done locally by the CLI) is not reproduced here yet — the pipeline doesn't
 * expose a URL for an archived original over HTTP, so `pageImageUrl` is always null for now; the
 * route's shape already has the field so the Review view (T060) can wire it in once that
 * artifact is served from somewhere the hosted UI can reach (e.g. Supabase Storage).
 */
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
    pageImageUrl: null,
  });
}
