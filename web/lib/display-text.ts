/**
 * Display-only word-spacing repair for mdna_extract's raw chunk text (Report 2's documented
 * pdfplumber word-merging quirk -- "Cashandcashequivalents", "CONSOLIDATEDBALANCESHEETS", etc.).
 *
 * A faithful TypeScript port of src/folio/display_text.py's identical fix for the CLI -- this app
 * queries Pinecone directly (app/api/search, app/api/trace), independent of the Python pipeline,
 * so the same fix has to exist here too. Keep the two in sync; see that module's docstring for the
 * full reasoning (why wordninja, why the length threshold, why the short-fragment guard).
 *
 * Uses the identical word-frequency corpus wordninja ships (web/lib/data/wordninja-words.json,
 * extracted verbatim from the installed Python package's wordninja_words.txt.gz) and the same
 * Viterbi/DP segmentation algorithm wordninja.py implements, so results match the CLI's exactly.
 *
 * Imported as a plain JS data module (not read from disk at runtime): a runtime fs read of a file
 * outside this module's own import graph isn't something Next's serverless bundler can see
 * statically, so it silently drops the file from the deployed function (the same class of bug
 * fixed once already for config/manifest.json, in next.config.ts's outputFileTracingIncludes — an
 * ordinary import sidesteps the whole problem instead of needing another tracing exception).
 */

import wordninjaWords from "./data/wordninja-words.json";

const MIN_SPLITTABLE_LENGTH = 10;

const SHORT_WORD_ALLOWLIST = new Set([
  "a", "an", "the", "of", "in", "on", "at", "to", "is", "as", "no", "or", "and", "for",
  "per", "net", "its", "it", "be", "by", "if", "us", "we", "do", "so", "up", "own", "end",
  "non",
]);

const ORDINAL_SUFFIXES = new Set(["st", "nd", "rd", "th"]);

let wordCost: Map<string, number> | null = null;
let maxWordLength = 0;

function loadLanguageModel() {
  if (wordCost) return;
  const words = wordninjaWords as string[];
  wordCost = new Map();
  const logTotal = Math.log(words.length);
  words.forEach((word, i) => {
    wordCost!.set(word, Math.log((i + 1) * logTotal));
  });
  maxWordLength = words.reduce((max, w) => Math.max(max, w.length), 0);
}

/** Viterbi word segmentation -- same algorithm as wordninja.py's LanguageModel.split/._split. */
function wordninjaSplit(s: string): string[] {
  loadLanguageModel();
  const parts = s.split(/[^a-zA-Z0-9']+/).filter(Boolean);
  const result: string[] = [];
  for (const part of parts) {
    result.push(...splitOne(part));
  }
  return result;
}

function splitOne(s: string): string[] {
  const n = s.length;
  const cost: number[] = [0];

  const bestMatch = (i: number): [number, number] => {
    const start = Math.max(0, i - maxWordLength);
    let best: [number, number] = [Infinity, 1];
    for (let k = 1; k <= i - start; k++) {
      const c = cost[i - k] + (wordCost!.get(s.slice(i - k, i).toLowerCase()) ?? 1e9999);
      if (c < best[0]) best = [c, k];
    }
    return best;
  };

  for (let i = 1; i <= n; i++) {
    cost.push(bestMatch(i)[0]);
  }

  const out: string[] = [];
  let i = n;
  while (i > 0) {
    const [, k] = bestMatch(i);
    const token = s.slice(i - k, i);
    let newToken = true;
    if (token !== "'" && out.length > 0) {
      const prev = out[out.length - 1];
      const prevIsApostropheS = prev === "'s";
      const digitFollowedByDigit = /[0-9]/.test(s[i - 1]) && /[0-9]/.test(prev[0]);
      if (prevIsApostropheS || digitFollowedByDigit) {
        out[out.length - 1] = token + prev;
        newToken = false;
      }
    }
    if (newToken) out.push(token);
    i -= k;
  }
  return out.reverse();
}

function joinTokens(tokens: string[]): string {
  const out: string[] = [];
  for (const tok of tokens) {
    if (tok === "'" || tok.startsWith("'") || tok === "s") {
      if (out.length > 0) out[out.length - 1] += tok;
      else out.push(tok);
    } else {
      out.push(tok);
    }
  }
  return out.join(" ");
}

function fixRun(run: string): string {
  if (run.length < MIN_SPLITTABLE_LENGTH) return run;
  const tokens = wordninjaSplit(run);
  if (tokens.length < 2) return run;
  for (const tok of tokens) {
    const bare = tok.replace(/^'+/, "");
    if (bare === "s") continue;
    if (bare.length > 0 && bare.length <= 2 && !SHORT_WORD_ALLOWLIST.has(bare.toLowerCase())) {
      return run;
    }
  }
  return joinTokens(tokens);
}

const LETTER_RUN_RE = /[A-Za-z]+(?:'[A-Za-z]+)*/g;
const LETTER_THEN_DIGIT_RE = /(?<=[A-Za-z])(?=[0-9$])/g;
const PUNCT_THEN_LETTER_RE = /(?<=[,.;])(?=[A-Za-z])/g;
const CURLY_APOSTROPHE_THEN_LETTER_RE = /(?<=[A-Za-z]\u2019)(?=[A-Za-z])/g;
const DIGIT_THEN_LETTERS_RE = /(?<=[0-9])([A-Za-z]+)/g;

export function reformatDisplayText(text: string): string {
  if (!text) return text;
  let out = text.replace(LETTER_THEN_DIGIT_RE, " ");
  out = out.replace(DIGIT_THEN_LETTERS_RE, (_match, letters: string) =>
    ORDINAL_SUFFIXES.has(letters.toLowerCase()) ? letters : " " + letters,
  );
  out = out.replace(PUNCT_THEN_LETTER_RE, " ");
  out = out.replace(CURLY_APOSTROPHE_THEN_LETTER_RE, " ");
  return out.replace(LETTER_RUN_RE, (run) => fixRun(run));
}
