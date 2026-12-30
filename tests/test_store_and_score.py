"""Unit tests for score.py — tasks.md T030. All results here are fabricated (right/partial/wrong),
never a real retrieval run, so a scoring bug can't hide behind a bad retrieval day.
"""

from folio.score import GoldenQuestion, SearchResult, score_question, summarize


def _golden(**overrides) -> GoldenQuestion:
    source_document = overrides.pop("source_document", "ARCA_Biopharma_Annual_Report.pdf")
    source_page = overrides.pop("source_page", 52)
    defaults = {
        "question_id": "FOLIO-001",
        "question": "What was the cash balance at December 31, 2022?",
        "expected_answer": "USD 42.445 million ($42,445 thousand).",
        "citations": [(source_document, source_page)],
        "ground_truth_context": "Balance sheet, 2022/2021: Cash and cash equivalents 42,445 / 53,359.",
        "difficulty": "easy",
        "category": "direct_fact",
        "answerable": True,
    }
    defaults.update(overrides)
    return GoldenQuestion(**defaults)


def _result(**overrides) -> SearchResult:
    defaults = {
        "filename": "ARCA_Biopharma_Annual_Report.pdf",
        "page_start": 52,
        "page_end": 52,
        "text": "Cash and cash equivalents 42,445 53,359",
        "score": 0.95,
    }
    defaults.update(overrides)
    return SearchResult(**defaults)


def test_right_result_is_a_full_hit_with_complete_evidence():
    golden = _golden()
    score = score_question(golden, [_result()])

    assert score.strict_hit is True
    assert score.accepted_hit is True
    assert score.evidence_complete is True
    assert score.source_accurate is True
    assert score.primary_miss_cause is None


def test_wrong_page_same_file_is_a_miss_not_silently_counted_as_a_hit():
    golden = _golden()
    wrong_page = _result(page_start=10, page_end=10, text="Unrelated content on page 10.")

    score = score_question(golden, [wrong_page])

    assert score.strict_hit is False
    assert score.accepted_hit is False
    assert score.primary_miss_cause == "search_wrong_page"


def test_wrong_file_entirely_is_a_retrieval_miss():
    golden = _golden()
    other_file = _result(filename="Atreca_Annual_Report.pdf", page_start=52, page_end=52)

    score = score_question(golden, [other_file])

    assert score.strict_hit is False
    assert score.accepted_hit is False
    assert score.primary_miss_cause == "retrieval"


def test_accepted_extra_page_counts_for_accepted_score_but_not_strict():
    """The dual strict/accepted-page edge case: correct evidence legitimately appears on more than
    one page, and the team has pre-reviewed and listed that extra page before scoring."""
    golden = _golden(source_page=52)
    extra_page_result = _result(page_start=53, page_end=53, text="Cash and cash equivalents 42,445")

    strict_only = score_question(golden, [extra_page_result])
    assert strict_only.strict_hit is False
    assert strict_only.accepted_hit is False  # not accepted without being pre-registered

    with_accepted = score_question(
        golden,
        [extra_page_result],
        accepted_pages={"ARCA_Biopharma_Annual_Report.pdf": [53]},
    )
    assert with_accepted.strict_hit is False
    assert with_accepted.accepted_hit is True


def test_right_page_but_missing_the_actual_figure_is_incomplete_evidence():
    """Right page, but the chunk cut before the number itself — a chunking/enrichment problem,
    not a retrieval problem (FR-020's root-cause split)."""
    golden = _golden()
    page_without_the_number = _result(text="Balance sheet continued. See next page for detail.")

    score = score_question(golden, [page_without_the_number])

    assert score.strict_hit is True
    assert score.evidence_complete is False
    assert score.primary_miss_cause == "chunking_or_enrichment"


def test_multiple_results_together_can_complete_evidence_even_if_split():
    golden = _golden()
    partial_a = _result(text="Cash and cash equivalents was reported at year end.")
    partial_b = _result(page_start=52, page_end=52, text="The figure was 42,445 thousand dollars.")

    score = score_question(golden, [partial_a, partial_b])

    assert score.strict_hit is True
    assert score.evidence_complete is True


def test_rounded_or_approximated_value_does_not_count_as_complete():
    """spec.md: 'A rounded or approximated figure is not accepted when the question asks for an
    exact value.' — 42.4 million is not the same numeric token as 42,445."""
    golden = _golden()
    rounded_result = _result(text="Cash and cash equivalents was approximately $42.4 million.")

    score = score_question(golden, [rounded_result])

    assert score.strict_hit is True
    assert score.evidence_complete is False


def test_cross_document_question_requires_evidence_from_every_cited_filing():
    """A comparison question cites one page per filing it compares — evidence from only one side
    must not count as a strict hit."""
    golden = _golden(
        question="Compare ARCA's and Atreca's R&D spend in 2022.",
        citations=[("ARCA_Biopharma_Annual_Report.pdf", 52), ("Atreca_Annual_Report.pdf", 83)],
    )
    only_one_side = [_result(filename="ARCA_Biopharma_Annual_Report.pdf", page_start=52, page_end=52)]

    one_side_only = score_question(golden, only_one_side)
    assert one_side_only.strict_hit is False

    both_sides = score_question(
        golden,
        [
            _result(filename="ARCA_Biopharma_Annual_Report.pdf", page_start=52, page_end=52),
            _result(filename="Atreca_Annual_Report.pdf", page_start=83, page_end=83, text="66,829"),
        ],
    )
    assert both_sides.strict_hit is True


def test_summarize_computes_hit_rate_and_scopes_to_answerable_questions_only():
    answerable_hit = score_question(_golden(question_id="FOLIO-001"), [_result()])
    answerable_miss = score_question(
        _golden(question_id="FOLIO-002"), [_result(page_start=1, page_end=1, text="nothing")]
    )
    unanswerable_entry = score_question(
        _golden(question_id="FOLIO-999", answerable=False), [_result(page_start=1, page_end=1)]
    )

    summary = summarize(
        [answerable_hit, answerable_miss, unanswerable_entry],
        answerable_question_ids={"FOLIO-001", "FOLIO-002"},
    )

    assert summary.total_answerable == 2
    assert summary.hit_rate_at_3_strict == 0.5
    assert len(summary.per_question) == 2  # the unanswerable entry is excluded
