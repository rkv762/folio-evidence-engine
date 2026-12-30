"use client";

import { useEffect, useState } from "react";
import { Nav } from "@/components/nav";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

interface ManifestClassInfo {
  namespace: string;
  chunkingStrategy: string | null;
  parser: string | null;
}

interface SearchResult {
  score: number;
  filename: string;
  pageStart: number;
  pageEnd: number;
  section: string;
  originalText: string;
}

// T059/T059a/T059b (FR-033/a/b): question box, top-3 results with citation, a strategy picker
// scoped to the question's resolved class's approved strategies, and side-by-side comparison
// when ≥2 are selected. Each panel's results come from its own independent /api/search call —
// never merged or re-ranked across strategies.
export default function ResearchPage() {
  const [documentClass, setDocumentClass] = useState("");
  const [classes, setClasses] = useState<Record<string, ManifestClassInfo>>({});
  const [question, setQuestion] = useState("");
  const [selectedStrategies, setSelectedStrategies] = useState<string[]>([]);
  const [resultsByStrategy, setResultsByStrategy] = useState<Record<string, SearchResult[]>>({});
  const [errorsByStrategy, setErrorsByStrategy] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetch("/api/manifest")
      .then((r) => r.json())
      .then((data) => setClasses(data.classes ?? {}))
      .catch(() => setClasses({}));
  }, []);

  const classNames = Object.keys(classes);

  function toggleStrategy(namespace: string) {
    setSelectedStrategies((prev) =>
      prev.includes(namespace) ? prev.filter((s) => s !== namespace) : [...prev, namespace],
    );
  }

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!documentClass || !question) return;
    setLoading(true);

    const strategiesToQuery = selectedStrategies.length > 0 ? selectedStrategies : [undefined];
    const nextResults: Record<string, SearchResult[]> = {};
    const nextErrors: Record<string, string> = {};

    await Promise.all(
      strategiesToQuery.map(async (strategy) => {
        const key = strategy ?? "default";
        const res = await fetch("/api/search", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question, documentClass, strategy }),
        });
        const data = await res.json();
        if (!res.ok) {
          nextErrors[key] = data.error ?? "Search failed.";
        } else {
          nextResults[key] = data.results ?? [];
        }
      }),
    );

    setResultsByStrategy(nextResults);
    setErrorsByStrategy(nextErrors);
    setLoading(false);
  }

  return (
    <div className="flex min-h-screen flex-col">
      <Nav />
      <main className="flex flex-1 flex-col gap-6 p-6">
        <Card>
          <CardHeader>
            <CardTitle>Ask a question</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSearch} className="flex flex-col gap-4">
              <div className="flex flex-col gap-2">
                <Label htmlFor="document-class">Document class</Label>
                <select
                  id="document-class"
                  className="h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm outline-none transition-colors focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"
                  value={documentClass}
                  onChange={(e) => {
                    setDocumentClass(e.target.value);
                    setSelectedStrategies([]);
                  }}
                >
                  <option value="">Select a class…</option>
                  {classNames.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
                {classNames.length === 0 && (
                  <p className="text-xs text-muted-foreground">
                    No approved classes yet — nothing in config/manifest.json has status: approved.
                  </p>
                )}
              </div>

              {documentClass && (
                <div className="flex flex-col gap-2">
                  <Label>Strategies to compare (T059a/T059b — optional, defaults to approved)</Label>
                  <div className="flex flex-wrap gap-2">
                    {Object.entries(classes)
                      .filter(([name]) => name === documentClass)
                      .map(([, info]) => (
                        <button
                          key={info.namespace}
                          type="button"
                          onClick={() => toggleStrategy(info.namespace)}
                          aria-pressed={selectedStrategies.includes(info.namespace)}
                          className={`rounded-full border px-3 py-1 text-xs transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/50 ${
                            selectedStrategies.includes(info.namespace)
                              ? "border-primary bg-primary text-primary-foreground"
                              : "border-muted-foreground/30 hover:bg-muted"
                          }`}
                        >
                          {info.chunkingStrategy} ({info.parser})
                        </button>
                      ))}
                  </div>
                </div>
              )}

              <div className="flex flex-col gap-2">
                <Label htmlFor="question">Question</Label>
                <Input
                  id="question"
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="e.g. What was the loan loss provision in 2022?"
                />
              </div>
              <Button type="submit" disabled={loading || !documentClass || !question}>
                {loading ? "Searching…" : "Search"}
              </Button>
            </form>
          </CardContent>
        </Card>

        {Object.keys(resultsByStrategy).length === 0 && Object.keys(errorsByStrategy).length === 0 && (
          <p className="text-sm text-muted-foreground">
            Results will appear here after you search — pick a document class and ask a question
            above.
          </p>
        )}

        <div className="grid gap-4 md:grid-cols-2">
          {Object.entries(resultsByStrategy).map(([strategy, results]) => (
            <Card key={strategy}>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Badge variant="outline">{strategy}</Badge>
                </CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col gap-3">
                {results.length === 0 && (
                  <p className="text-sm text-muted-foreground">No results.</p>
                )}
                {results.map((r, i) => (
                  <div key={i} className="rounded border p-3 text-sm">
                    <div className="mb-1 flex items-center justify-between text-xs text-muted-foreground">
                      <span>
                        {r.filename} p.{r.pageStart}-{r.pageEnd} ({r.section || "no section"})
                      </span>
                      <span>score {r.score.toFixed(3)}</span>
                    </div>
                    <p className="whitespace-pre-wrap">{r.originalText.slice(0, 400)}</p>
                  </div>
                ))}
              </CardContent>
            </Card>
          ))}
          {Object.entries(errorsByStrategy).map(([strategy, error]) => (
            <Card key={strategy}>
              <CardContent className="pt-6 text-sm text-destructive">{error}</CardContent>
            </Card>
          ))}
        </div>
      </main>
    </div>
  );
}
