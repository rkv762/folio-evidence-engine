"use client";

import { Fragment, useState } from "react";
import { Nav } from "@/components/nav";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

interface TraceResult {
  recordId: string;
  filename: string | null;
  pageStart: number | null;
  pageEnd: number | null;
  section: string | null;
  strategy: string | null;
  sourceBlockIds: string[];
  originalText: string;
  enrichment: Record<string, unknown>;
  pageImageUrl: string | null;
}

// T060 (FR-034): original text beside page image, enrichment visibly separated, tables as
// tables with no altered values. Placeholder scope: enrichment is shown as a labeled key/value
// list (still "visibly separated" from the chunk text); table re-rendering is left for a later
// pass. pageImageUrl is a short-lived signed Supabase Storage URL (app/api/trace/route.ts) and is
// null only when that record predates the page-image sync step or its original PDF was never
// archived -- not an error, just nothing to show yet.
export default function ReviewPage() {
  const [documentClass, setDocumentClass] = useState("");
  const [recordId, setRecordId] = useState("");
  const [result, setResult] = useState<TraceResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleTrace(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    setResult(null);

    const params = new URLSearchParams({ recordId, documentClass });
    const res = await fetch(`/api/trace?${params}`);
    const data = await res.json();
    setLoading(false);
    if (!res.ok) {
      setError(data.error ?? "Trace failed.");
      return;
    }
    setResult(data);
  }

  return (
    <div className="flex min-h-screen flex-col">
      <Nav />
      <main className="flex flex-1 flex-col gap-6 p-6">
        <Card>
          <CardHeader>
            <CardTitle>Trace a record</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleTrace} className="flex flex-wrap items-end gap-4">
              <div className="flex flex-col gap-2">
                <Label htmlFor="document-class">Document class</Label>
                <Input
                  id="document-class"
                  value={documentClass}
                  onChange={(e) => setDocumentClass(e.target.value)}
                  placeholder="financial_extract"
                />
              </div>
              <div className="flex flex-col gap-2">
                <Label htmlFor="record-id">Record ID</Label>
                <Input
                  id="record-id"
                  value={recordId}
                  onChange={(e) => setRecordId(e.target.value)}
                  className="w-96"
                />
              </div>
              <Button type="submit" disabled={loading || !documentClass || !recordId}>
                {loading ? "Tracing…" : "Trace"}
              </Button>
            </form>
            {error && <p className="mt-4 text-sm text-destructive">{error}</p>}
          </CardContent>
        </Card>

        {result && (
          <div className="grid gap-4 md:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Original text</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="mb-2 text-xs text-muted-foreground">
                  {result.filename} p.{result.pageStart}-{result.pageEnd} (
                  {result.section || "no section"}) — strategy: {result.strategy}
                </p>
                <p className="whitespace-pre-wrap text-sm">{result.originalText}</p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Enrichment</CardTitle>
              </CardHeader>
              <CardContent>
                {Object.keys(result.enrichment).length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No enrichment metadata on this record.
                  </p>
                ) : (
                  <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
                    {Object.entries(result.enrichment).map(([k, v]) => (
                      <Fragment key={k}>
                        <dt className="font-medium text-muted-foreground">{k}</dt>
                        <dd>{String(v)}</dd>
                      </Fragment>
                    ))}
                  </dl>
                )}
              </CardContent>
            </Card>
            <Card className="md:col-span-2">
              <CardHeader>
                <CardTitle className="text-base">Source page image</CardTitle>
              </CardHeader>
              <CardContent>
                {result.pageImageUrl ? (
                  // A short-lived signed URL to a private Supabase Storage object, different on
                  // every trace — not a fit for next/image's static remote-domain allowlist.
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={result.pageImageUrl}
                    alt={`${result.filename ?? "source"} p.${result.pageStart ?? "?"}`}
                    className="max-h-[32rem] rounded border"
                  />
                ) : (
                  <p className="text-sm text-muted-foreground">
                    No page image for this record yet — either it predates the page-image sync
                    step, or its original PDF was never archived. Run <code>folio sync</code> after
                    an ingest that includes this filing.
                  </p>
                )}
              </CardContent>
            </Card>
          </div>
        )}
      </main>
    </div>
  );
}
