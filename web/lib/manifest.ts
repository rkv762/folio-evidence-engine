import { readFile } from "node:fs/promises";
import path from "node:path";

// Mirrors src/folio/manifest.py's ManifestEntry/Manifest — this app never re-derives what's
// approved, it reads the same file the pipeline enforces (FR-031: the UI reimplements nothing).
export interface ManifestEntry {
  document_class: string;
  status: "draft" | "approved";
  parser: "docling" | "pdfplumber" | null;
  chunking_strategy: string | null;
  max_tokens: number;
  enrichment_enabled: boolean;
  justifying_experiment: string | null;
  namespace: string | null;
}

export interface Manifest {
  version: string;
  classes: Record<string, ManifestEntry>;
}

// The pipeline's config/manifest.json, read directly from the deploy artifact (not duplicated
// into Supabase) — see tasks.md T055a's own note on this choice.
const MANIFEST_PATH = path.join(process.cwd(), "..", "config", "manifest.json");

export async function loadManifest(): Promise<Manifest> {
  const raw = await readFile(MANIFEST_PATH, "utf-8");
  return JSON.parse(raw) as Manifest;
}

/** Never returns a draft entry — mirrors manifest.py's approved_entry() refusal. */
export async function approvedEntry(documentClass: string): Promise<ManifestEntry | null> {
  const manifest = await loadManifest();
  const entry = manifest.classes[documentClass];
  if (!entry || entry.status !== "approved") return null;
  return entry;
}

/** Every approved class, each with the list of namespaces the strategy picker (T059a) can choose. */
export async function approvedClasses(): Promise<Record<string, ManifestEntry>> {
  const manifest = await loadManifest();
  return Object.fromEntries(
    Object.entries(manifest.classes).filter(([, entry]) => entry.status === "approved"),
  );
}
