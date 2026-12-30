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

async function loadFailures(): Promise<{ rows: FileOutcomeRow[]; error: string | null }> {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) return { rows: [], error: "Not signed in." };

  const admin = createAdminClient();
  const { data, error } = await admin
    .from("file_outcomes")
    .select("document_id, filename, outcome, reason, manifest_version, document_class, recorded_at")
    .eq("outcome", "failed")
    .order("recorded_at", { ascending: false });

  if (error) return { rows: [], error: error.message };
  return { rows: (data ?? []) as FileOutcomeRow[], error: null };
}

// T061 (FR-035): past runs, failure step/reason, Retry action, the T050 deliberate-failure
// fixture available but off by default and labeled as deliberate. Placeholder scope: Retry
// triggers no live action yet — same reasoning as Operations' run trigger (ingestion doesn't run
// from the serverless function); this view surfaces what `folio retry` would act on.
export default async function EngineeringPage() {
  const { rows, error } = await loadFailures();

  return (
    <div className="flex min-h-screen flex-col">
      <Nav />
      <main className="flex flex-1 flex-col gap-6 p-6">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between gap-2">
            <CardTitle>Failed runs</CardTitle>
            <Badge variant="outline">Read-only — fixes run from the CLI, not from here</Badge>
          </CardHeader>
          <CardContent>
            {error ? (
              <p className="text-sm text-destructive">
                {error} — no Supabase project is configured yet for this scaffold.
              </p>
            ) : rows.length === 0 ? (
              <p className="text-sm text-muted-foreground">No failed outcomes recorded.</p>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Filename</TableHead>
                    <TableHead>Class</TableHead>
                    <TableHead>Reason</TableHead>
                    <TableHead>To fix (not clickable)</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((row) => (
                    <TableRow key={row.document_id}>
                      <TableCell className="font-mono text-xs">{row.filename}</TableCell>
                      <TableCell>{row.document_class ?? "—"}</TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        {row.reason ?? "—"}
                      </TableCell>
                      <TableCell>
                        <code className="rounded bg-muted px-1.5 py-0.5 text-xs">folio retry</code>
                        <span className="ml-1 text-xs text-muted-foreground">from the CLI</span>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between gap-2">
            <CardTitle>T050 deliberate-failure fixture</CardTitle>
            <Badge variant="outline">Reference only</Badge>
          </CardHeader>
          <CardContent className="text-sm text-muted-foreground">
            <p>
              <code>tests/fixtures/corrupt_truncated.pdf</code> is a deterministic, deliberately
              corrupt PDF kept in the repo so a bad-result investigation can be demoed on cue — it
              is never ingested automatically and is not wired into this UI. To demonstrate it, run:
            </p>
            <pre className="mt-2 overflow-x-auto rounded bg-muted p-3 text-xs">
              {"folio ingest --inbox tests/fixtures --manifest config/manifest.json"}
            </pre>
          </CardContent>
        </Card>
      </main>
    </div>
  );
}
