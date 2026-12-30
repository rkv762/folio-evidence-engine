import { Pinecone } from "@pinecone-database/pinecone";

// FR-017: fixed similarity search — same model, same top-k/no-filter/no-rerank methodology as
// `folio search` (src/folio/store.py). Server-side only — see app/api/search/route.ts.
export const EMBEDDING_MODEL = "llama-text-embed-v2";

let client: Pinecone | null = null;

export function getPineconeClient(): Pinecone {
  if (!client) {
    client = new Pinecone({ apiKey: process.env.PINECONE_API_KEY! });
  }
  return client;
}
