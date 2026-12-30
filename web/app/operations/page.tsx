import { Nav } from "@/components/nav";
import { createClient } from "@/lib/supabase/server";
import { createAdminClient } from "@/lib/supabase/admin";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

type FileOutcomeRow = {
  document_id: string;
  filename: string;
  outcome: string;
  reason: string | null;
  manifest_version: string | null;
  document_class: string | null;
  recorded_at: string;
};

async function loadOutcomes(): Promise<{ rows: FileOutcomeRow[]; error: string | null }> {
  // Mirrors app/api/status/route.ts's own query — a Server Component can read Supabase directly
  // rather than round-tripping through its own API route.
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) return { rows: [], error: "Not signed in." };

  const admin = createAdminClient();
  const { data, error } = await admin
    .from("file_outcomes")
    .select("document_id, filename, outcome, reason, manifest_version, document_class, recorded_at")
    .order("recorded_at", { ascending: false });

  if (error) return { rows: [], error: error.message };

  const latestByDocument = new Map<string, FileOutcomeRow>();
  for (const row of (data ?? []) as FileOutcomeRow[]) {
    if (!latestByDocument.has(row.document_id)) latestByDocument.set(row.document_id, row);
  }
  return { rows: Array.from(latestByDocument.values()), error: null };
}

const OUTCOME_VARIANT: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  completed: "default",
  skipped: "secondary",
  needs_review: "outline",
  failed: "destructive",
};

// T058 (FR-032): inbox file list, run trigger, live output, before/after record count.
// Placeholder scope: shows run history from Supabase; "run trigger" explains why it isn't live
// (see app/api/ingest/route.ts's own docstring) rather than silently omitting the control.
export default async function OperationsPage() {
  const { rows, error } = await loadOutcomes();

  return (
    <div className="flex min-h-screen flex-col">
      <Nav />
      <main className="flex flex-1 flex-col gap-6 p-6">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between gap-2">
            <CardTitle>Run ingestion</CardTitle>
            <Badge variant="outline">Read-only — no button on this page runs anything</Badge>
          </CardHeader>
          <CardContent className="text-sm text-muted-foreground">
            Ingestion runs from the CLI (<code>folio ingest</code>) or its own scheduled job, not
            from this page — Docling is too heavy for a serverless function (see T064&apos;s note).
            This page only displays what already happened; it doesn&apos;t trigger a run. Results
            below update after <code>folio sync</code> mirrors the latest local run history into
            Supabase.
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between gap-2">
            <CardTitle>Per-file outcomes</CardTitle>
            <Badge variant="outline">Read-only</Badge>
          </CardHeader>
          <CardContent>
            {error ? (
              <p className="text-sm text-destructive">
                {error} — no Supabase project is configured yet for this scaffold.
              </p>
            ) : rows.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No runs recorded yet in Supabase&apos;s mirrored run history.
              </p>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Filename</TableHead>
                    <TableHead>Class</TableHead>
                    <TableHead>Outcome</TableHead>
                    <TableHead>Reason</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((row) => (
                    <TableRow key={row.document_id}>
                      <TableCell className="font-mono text-xs">{row.filename}</TableCell>
                      <TableCell>{row.document_class ?? "—"}</TableCell>
                      <TableCell>
                        <Badge variant={OUTCOME_VARIANT[row.outcome] ?? "outline"}>
                          {row.outcome}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        {row.reason ?? "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </main>
    </div>
  );
}
