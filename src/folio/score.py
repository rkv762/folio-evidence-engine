"""Scoring primitives — tasks.md T029, spec.md's "Scoring methodology" (dual strict/accepted-page).

Pure functions over plain data, with no Pinecone or golden-CSV dependency, so they can be built and
unit-tested against fabricated right/partial/wrong results first (T030), independent of any real
retrieval run — exactly as tasks.md requires, so a scoring bug can't hide behind "the retrieval was
also bad that day."
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_NUMBER_RE = re.compile(r"\d[\d,]*\.?\d*")


@dataclass
class GoldenQuestion:
    question_id: str
    question: str
    expected_answer: str
    # (filename, page) pairs. Most questions cite exactly one; a cross-document comparison
    # question (e.g. "compare ARCA's and Atreca's R&D spend") cites one page per filing it compares.
    citations: list[tuple[str, int]]
    ground_truth_context: str
    difficulty: str
    category: str
    answerable: bool

    @property
    def source_document(self) -> str:
        """The first cited filing — convenience accessor for the (overwhelmingly common)
        single-citation case."""
        return self.citations[0][0]

    @property
    def source_page(self) -> int:
        return self.citations[0][1]


@dataclass
class SearchResult:
    filename: str
    page_start: int
    page_end: int
    text: str
    score: float = 0.0

    def covers_page(self, page: int) -> bool:
        return self.page_start <= page <= self.page_end


@dataclass
class QuestionScore:
    question_id: str
    strict_hit: bool
    accepted_hit: bool
    evidence_complete: bool
    source_accurate: bool
    primary_miss_cause: str | None = None


@dataclass
class EvaluationSummary:
    total_answerable: int
    hit_rate_at_3_strict: float
    hit_rate_at_3_accepted: float
    evidence_completeness_strict: float
    source_accuracy: float
    per_question: list[QuestionScore] = field(default_factory=list)


def _numbers_in(text: str) -> set[str]:
    """Normalized numeric tokens (commas stripped) — used as a heuristic evidence-completeness
    check: does the combined top-3 text contain the figure(s) the expected answer cites. This is a
    proxy, not a replacement for a human reading "does this collectively carry the needed value,
    period, unit and scope" (spec.md's own definition) — it catches the case where the right number
    simply never appears, which is the sharpest, most checkable part of that judgment.
    """
    return {n.replace(",", "") for n in _NUMBER_RE.findall(text) if n.replace(",", "").strip(".")}


def score_question(
    golden: GoldenQuestion,
    top_results: list[SearchResult],
    *,
    accepted_pages: dict[str, list[int]] | None = None,
) -> QuestionScore:
    """Score one question's top-3 (or fewer) results against the golden dataset's own answer.

    `accepted_pages` maps a filename to extra pages the team has separately pre-reviewed and
    confirmed carry the same value/period/unit/scope (spec.md: "written down before scoring, not
    extended after seeing which pages a given experiment happened to return").
    """
    accepted_pages = accepted_pages or {}

    def _citation_covered(filename: str, page: int, *, allow_accepted_extra: bool) -> bool:
        same_file = [r for r in top_results if r.filename == filename]
        if any(r.covers_page(page) for r in same_file):
            return True
        if allow_accepted_extra:
            extra = set(accepted_pages.get(filename, []))
            return any(any(r.covers_page(p) for p in extra) for r in same_file)
        return False

    # Every cited (filename, page) pair must be covered — a cross-document comparison question
    # isn't answered by evidence from only one side of the comparison.
    strict_hit = all(
        _citation_covered(f, p, allow_accepted_extra=False) for f, p in golden.citations
    )
    accepted_hit = strict_hit or all(
        _citation_covered(f, p, allow_accepted_extra=True) for f, p in golden.citations
    )
    cited_filenames = {f for f, _ in golden.citations}
    any_cited_file_present = any(r.filename in cited_filenames for r in top_results)

    combined_text = "\n".join(r.text for r in top_results)
    expected_numbers = _numbers_in(golden.expected_answer)
    found_numbers = _numbers_in(combined_text)
    # Intersection, not subset: `expected_answer` often restates one figure in two notations
    # ("USD 42.445 million ($42,445 thousand)"), but a real source chunk only shows one of them —
    # requiring every notation to appear would make this heuristic fail on correct evidence.
    evidence_complete = bool(expected_numbers) and bool(expected_numbers & found_numbers)

    source_accurate = strict_hit or accepted_hit

    primary_miss_cause = None
    if not accepted_hit:
        primary_miss_cause = "retrieval" if not any_cited_file_present else "search_wrong_page"
    elif not evidence_complete:
        primary_miss_cause = "chunking_or_enrichment"

    return QuestionScore(
        question_id=golden.question_id,
        strict_hit=strict_hit,
        accepted_hit=accepted_hit,
        evidence_complete=evidence_complete,
        source_accurate=source_accurate,
        primary_miss_cause=primary_miss_cause,
    )


def summarize(
    scores: list[QuestionScore], *, answerable_question_ids: set[str] | None = None
) -> EvaluationSummary:
    """SC-001/SC-002: Hit Rate@3, evidence completeness, source accuracy — over answerable
    questions only, matching SC-002's own scope ("on the 25 answerable questions").
    """
    if answerable_question_ids is not None:
        scores = [s for s in scores if s.question_id in answerable_question_ids]
    n = len(scores)
    if n == 0:
        return EvaluationSummary(0, 0.0, 0.0, 0.0, 0.0, [])

    return EvaluationSummary(
        total_answerable=n,
        hit_rate_at_3_strict=sum(s.strict_hit for s in scores) / n,
        hit_rate_at_3_accepted=sum(s.accepted_hit for s in scores) / n,
        evidence_completeness_strict=sum(s.evidence_complete for s in scores if s.strict_hit)
        / max(1, sum(s.strict_hit for s in scores)),
        source_accuracy=sum(s.source_accurate for s in scores) / n,
        per_question=scores,
    )
