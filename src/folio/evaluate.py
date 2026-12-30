"""Runs the golden dataset against a given namespace and scores it — tasks.md T029 (orchestration
half; score.py holds the pure scoring logic), T031.
"""

from __future__ import annotations

import csv
import json
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from .score import EvaluationSummary, GoldenQuestion, SearchResult, score_question, summarize
from .store import PineconeStore

GOLDEN_DATASET_PATH = "Questions/Folio_Golden_Dataset.csv"


def _parse_citations(source_document: str, source_page: str) -> list[tuple[str, int]]:
    """A cross-document comparison question cites one page per filing, pipe-delimited and
    positionally paired — e.g. "ARCA...pdf | Atreca...pdf" with "53 | 83"."""
    filenames = [f.strip() for f in source_document.split("|")]
    pages = [p.strip() for p in source_page.split("|")]
    if len(filenames) != len(pages):
        raise ValueError(
            f"source_document and source_page have different citation counts: "
            f"{source_document!r} vs {source_page!r}"
        )
    return list(zip(filenames, (int(p) for p in pages), strict=True))


def load_golden_dataset(path: str | Path = GOLDEN_DATASET_PATH) -> list[GoldenQuestion]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        return [
            GoldenQuestion(
                question_id=row["question_id"],
                question=row["question"],
                expected_answer=row["expected_answer"],
                citations=_parse_citations(row["source_document"], row["source_page"]),
                ground_truth_context=row["ground_truth_context"],
                difficulty=row["difficulty"],
                category=row["category"],
                answerable=row["answerable"].strip().lower() == "true",
            )
            for row in reader
        ]


def run_experiment(
    golden_questions: list[GoldenQuestion],
    *,
    store: PineconeStore,
    namespace: str,
    document_class_filter: set[str] | None = None,
    top_k: int = 3,
    accepted_pages: dict[str, list[int]] | None = None,
    retrieval_mode: Literal["fixed", "narrative_boosted"] = "fixed",
) -> EvaluationSummary:
    """Search every golden-dataset question (optionally restricted to the filings of one document
    class, since an experiment's namespace only holds that class's records) against `namespace`,
    score each, and summarize. Only answerable questions are scored (SC-002's own scope); an
    unanswerable question is reported separately in `per_question` but excluded from the rates.
    """
    scope = [
        q
        for q in golden_questions
        if document_class_filter is None
        or any(f in document_class_filter for f, _ in q.citations)
    ]
    answerable_ids = {q.question_id for q in scope if q.answerable}

    scores = []
    for golden in scope:
        vectors, _truncated = store.embed([golden.question], input_type="query")
        raw_results = store.search(
            vectors[0], namespace=namespace, top_k=top_k, mode=retrieval_mode
        )
        results = [
            SearchResult(
                filename=r["metadata"].get("filename", ""),
                page_start=int(r["metadata"].get("page_start", -1)),
                page_end=int(r["metadata"].get("page_end", -1)),
                text=r["metadata"].get("original_text", ""),
                score=r["score"],
            )
            for r in raw_results
        ]
        scores.append(score_question(golden, results, accepted_pages=accepted_pages))

    return summarize(scores, answerable_question_ids=answerable_ids)


def write_summary(summary: EvaluationSummary, path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "total_answerable": summary.total_answerable,
        "hit_rate_at_3_strict": summary.hit_rate_at_3_strict,
        "hit_rate_at_3_accepted": summary.hit_rate_at_3_accepted,
        "evidence_completeness_strict": summary.evidence_completeness_strict,
        "source_accuracy": summary.source_accuracy,
        "per_question": [asdict(s) for s in summary.per_question],
    }
    Path(path).write_text(json.dumps(payload, indent=2))
