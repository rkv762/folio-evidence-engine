"""Table-continuation rule — plan.md LLD §3, spec.md FR-010/FR-011.

A heading/column set is carried from page N to page N+1 only if **all five** checks pass. Any failing
check means the row is kept but flagged `heading_not_carried` — never an invented heading. This is a pure
function so it is independently unit-testable against fabricated edge cases without a live parser run.
"""

from __future__ import annotations

from dataclasses import dataclass

from .document import ParsedBlock


@dataclass
class ContinuationChecks:
    """The five signals the rule evaluates — plan.md LLD §3, numbered to match."""

    table_is_last_content_on_page_n: bool  # (1) ignoring running footers
    page_n_plus_1_opens_with_table_rows: bool  # (2) ignoring running headers
    column_count_n: int  # (3) column count/position match between the two pages
    column_count_n_plus_1: int
    new_table_title_on_n_plus_1: bool  # (4) no new table title introduced
    year_n: str | None  # (4) no conflicting year/entity/unit
    year_n_plus_1: str | None
    entity_n: str | None
    entity_n_plus_1: str | None
    unit_n: str | None
    unit_n_plus_1: str | None
    same_section: bool  # (5) both pages in the same section


@dataclass
class ContinuationResult:
    carried: bool
    failing_checks: list[str]
    warning: str | None  # e.g. "heading_not_carried" for a ParsedBlock.warnings entry


_CHECK_NAMES = [
    "table_is_last_content_on_page_n",
    "page_n_plus_1_opens_with_table_rows",
    "column_count_matches",
    "no_new_table_title_or_conflicting_year_entity_unit",
    "same_section",
]


def evaluate_continuation(checks: ContinuationChecks) -> ContinuationResult:
    failing: list[str] = []

    if not checks.table_is_last_content_on_page_n:
        failing.append(_CHECK_NAMES[0])
    if not checks.page_n_plus_1_opens_with_table_rows:
        failing.append(_CHECK_NAMES[1])
    if checks.column_count_n != checks.column_count_n_plus_1:
        failing.append(_CHECK_NAMES[2])

    conflicting_year = (
        checks.year_n is not None
        and checks.year_n_plus_1 is not None
        and checks.year_n != checks.year_n_plus_1
    )
    conflicting_entity = (
        checks.entity_n is not None
        and checks.entity_n_plus_1 is not None
        and checks.entity_n != checks.entity_n_plus_1
    )
    conflicting_unit = (
        checks.unit_n is not None
        and checks.unit_n_plus_1 is not None
        and checks.unit_n != checks.unit_n_plus_1
    )
    if checks.new_table_title_on_n_plus_1 or conflicting_year or conflicting_entity or conflicting_unit:
        failing.append(_CHECK_NAMES[3])

    if not checks.same_section:
        failing.append(_CHECK_NAMES[4])

    if failing:
        return ContinuationResult(carried=False, failing_checks=failing, warning="heading_not_carried")
    return ContinuationResult(carried=True, failing_checks=[], warning=None)


def table_is_last_content_on_page(page_blocks: list[ParsedBlock]) -> bool:
    """Check (1): is the last non-footnote block on the page a table?

    Running footers/footnotes are ignored — a footnote after the table doesn't disqualify it.
    """
    for block in reversed(page_blocks):
        if block.block_type == "footnote":
            continue
        return block.block_type == "table"
    return False


def page_opens_with_table_rows(page_blocks: list[ParsedBlock]) -> bool:
    """Check (2): does the page's first non-heading block look like table rows?

    A running page header (heading-typed, or a heading_path repeated from the prior page) is ignored.
    """
    for block in page_blocks:
        if block.block_type == "heading":
            continue
        return block.block_type == "table"
    return False
