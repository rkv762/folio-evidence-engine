"""Unit tests for the table-continuation rule — tasks.md T016, plan.md LLD §3.

Fabricated two-page scenarios covering each of the 5 checks independently, plus the documented real-world
shapes: same-table-different-year, group-vs-company-only entity mismatch, and a sideways-split table
(column count mismatch).
"""

from folio.continuation import (
    ContinuationChecks,
    evaluate_continuation,
    page_opens_with_table_rows,
    table_is_last_content_on_page,
)
from folio.document import ParsedBlock


def _checks(**overrides) -> ContinuationChecks:
    defaults = {
        "table_is_last_content_on_page_n": True,
        "page_n_plus_1_opens_with_table_rows": True,
        "column_count_n": 6,
        "column_count_n_plus_1": 6,
        "new_table_title_on_n_plus_1": False,
        "year_n": "2022",
        "year_n_plus_1": "2022",
        "entity_n": "Acme Corp",
        "entity_n_plus_1": "Acme Corp",
        "unit_n": "$'000",
        "unit_n_plus_1": "$'000",
        "same_section": True,
    }
    defaults.update(overrides)
    return ContinuationChecks(**defaults)


def test_all_checks_pass_heading_is_carried():
    result = evaluate_continuation(_checks())
    assert result.carried is True
    assert result.failing_checks == []
    assert result.warning is None


def test_table_not_last_content_on_page_n_blocks_carry():
    result = evaluate_continuation(_checks(table_is_last_content_on_page_n=False))
    assert result.carried is False
    assert "table_is_last_content_on_page_n" in result.failing_checks
    assert result.warning == "heading_not_carried"


def test_page_n_plus_1_does_not_open_with_rows_blocks_carry():
    result = evaluate_continuation(_checks(page_n_plus_1_opens_with_table_rows=False))
    assert result.carried is False
    assert "page_n_plus_1_opens_with_table_rows" in result.failing_checks


def test_sideways_split_table_column_count_mismatch_blocks_carry():
    """Documented real-world shape: a table split sideways (different column counts per page)."""
    result = evaluate_continuation(_checks(column_count_n=8, column_count_n_plus_1=4))
    assert result.carried is False
    assert "column_count_matches" in result.failing_checks


def test_same_table_different_year_blocks_carry():
    """Documented real-world shape: a new table happens to look structurally similar but is a
    different year's table, not a continuation — the year-conflict check must catch this."""
    result = evaluate_continuation(_checks(year_n="2022", year_n_plus_1="2021"))
    assert result.carried is False
    assert "no_new_table_title_or_conflicting_year_entity_unit" in result.failing_checks


def test_group_vs_company_only_entity_mismatch_blocks_carry():
    """Documented real-world shape: page N is the consolidated group table, page N+1 is a
    company-only table for a subsidiary — same shape, different entity."""
    result = evaluate_continuation(_checks(entity_n="Acme Group", entity_n_plus_1="Acme Subsidiary Ltd"))
    assert result.carried is False
    assert "no_new_table_title_or_conflicting_year_entity_unit" in result.failing_checks


def test_new_table_title_on_next_page_blocks_carry_even_if_everything_else_matches():
    result = evaluate_continuation(_checks(new_table_title_on_n_plus_1=True))
    assert result.carried is False
    assert "no_new_table_title_or_conflicting_year_entity_unit" in result.failing_checks


def test_different_section_blocks_carry():
    result = evaluate_continuation(_checks(same_section=False))
    assert result.carried is False
    assert "same_section" in result.failing_checks


def test_multiple_failing_checks_are_all_reported_not_just_the_first():
    result = evaluate_continuation(
        _checks(column_count_n=8, column_count_n_plus_1=4, same_section=False)
    )
    assert result.carried is False
    assert "column_count_matches" in result.failing_checks
    assert "same_section" in result.failing_checks
    assert len(result.failing_checks) == 2


def _block(block_type: str, position: int) -> ParsedBlock:
    return ParsedBlock.new(
        document_id="doc1", page=1, position=position, block_type=block_type, text="x", parser="docling"
    )


def test_table_is_last_content_ignores_trailing_footnote():
    page_blocks = [_block("paragraph", 0), _block("table", 1), _block("footnote", 2)]
    assert table_is_last_content_on_page(page_blocks) is True


def test_table_is_last_content_false_when_prose_follows_table():
    page_blocks = [_block("table", 0), _block("paragraph", 1)]
    assert table_is_last_content_on_page(page_blocks) is False


def test_page_opens_with_rows_ignores_leading_running_header():
    page_blocks = [_block("heading", 0), _block("table", 1)]
    assert page_opens_with_table_rows(page_blocks) is True


def test_page_opens_with_rows_false_when_prose_comes_first():
    page_blocks = [_block("paragraph", 0), _block("table", 1)]
    assert page_opens_with_table_rows(page_blocks) is False
