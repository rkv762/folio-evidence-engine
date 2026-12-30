import { NextRequest, NextResponse } from "next/server";
import { createClient } from "@/lib/supabase/server";
import { approvedClasses, approvedEntry } from "@/lib/manifest";
import { EMBEDDING_MODEL, getPineconeClient } from "@/lib/pinecone";
import { reformatDisplayText } from "@/lib/display-text";

export interface SearchResult {
  score: number;
  filename: string;
  pageStart: number;
  pageEnd: number;
  section: string;
  originalText: string;
}

/**
 * T055: server-side only — mirrors `folio search` (src/folio/cli.py). FR-017: fixed top-3,
 * no filters, no reranking — identical methodology to the CLI and to every evaluation run, so a
 * result here means the same thing it does on the command line. Accepts an optional `strategy`
 * (namespace) parameter (FR-033a); defaults to the class's approved production namespace.
 */
export async function POST(request: NextRequest) {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) {
    return NextResponse.json({ error: "Not signed in." }, { status: 401 });
  }

  const body = await request.json();
  const question: string | undefined = body?.question;
  const documentClass: string | undefined = body?.documentClass;
  const strategy: string | undefined = body?.strategy;
  const topK: number = body?.topK ?? 3;

  if (!question || !documentClass) {
    return NextResponse.json(
      { error: "question and documentClass are both required." },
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

  let namespace = entry.namespace ?? documentClass;
  if (strategy) {
    // FR-033a: never let a client pick an unapproved/draft namespace — the picker is populated
    // from /api/manifest, but this guards the case where a client calls search directly.
    const classes = await approvedClasses();
    const allowedNamespaces = Object.values(classes)
      .map((e) => e.namespace ?? e.document_class)
      .filter(Boolean);
    if (!allowedNamespaces.includes(strategy)) {
      return NextResponse.json({ error: `${strategy} is not an approved namespace.` }, { status: 400 });
    }
    namespace = strategy;
  }

  const pinecone = getPineconeClient();
  const embedded = await pinecone.inference.embed({
    model: EMBEDDING_MODEL,
    inputs: [question],
    parameters: { inputType: "query", truncate: "END" },
  });
  const embedding = embedded.data[0];
  if (embedding.vectorType !== "dense") {
    return NextResponse.json({ error: "Expected a dense embedding." }, { status: 502 });
  }
  const vector = embedding.values;

  const index = pinecone.index(process.env.PINECONE_INDEX_NAME ?? "folio");
  const queryResult = await index.namespace(namespace).query({
    vector,
    topK,
    includeMetadata: true,
  });

  const results: SearchResult[] = (queryResult.matches ?? []).map((m) => {
    const meta = (m.metadata ?? {}) as Record<string, unknown>;
    return {
      score: m.score ?? 0,
      filename: String(meta.filename ?? ""),
      pageStart: Number(meta.page_start ?? 0),
      pageEnd: Number(meta.page_end ?? 0),
      section: String(meta.section ?? ""),
      originalText: reformatDisplayText(String(meta.original_text ?? "")),
    };
  });

  return NextResponse.json({ namespace, results });
}
