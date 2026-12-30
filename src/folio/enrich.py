"""Enrichment — spec.md FR-013/FR-014, Constitution Principle III analog.

Adds labels (company, period, currency, unit, section path, table title, columns) to a chunk's
`enrichment` dict — **never** into `original_text`, which stays exactly what the parser produced. This
module uses structural signals we already have reliably (heading_path, a table's own header row) plus
simple regex heuristics for unit/period/currency, since there is no manifest-driven, per-class NLP rule
set yet (that is an experiment outcome, tasks.md T018, not something to invent here).

Where a table chunk has no detectable unit or period, `review_flag` is set rather than guessing — this
is the exact ambiguity the client brief's incident story warns about (a reader unable to tell which
column is which year), so silence here is treated as a reviewable gap, not a non-issue.
"""

from __future__ import annotations

import re
from typing import Literal

from .document import Chunk, ParsedBlock

_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
_UNIT_PATTERNS = [
    (re.compile(r"\(?dollars?\s+in\s+thousands\)?", re.IGNORECASE), "$'000"),
    (re.compile(r"\(?dollars?\s+in\s+millions\)?", re.IGNORECASE), "$MM"),
    (re.compile(r"£\s*'?000"), "£'000"),
    (re.compile(r"\$\s*'?000"), "$'000"),
]
_CURRENCY_SYMBOL_RE = re.compile(r"[$£€]")
_CURRENCY_BY_SYMBOL = {"$": "USD", "£": "GBP", "€": "EUR"}


def _detect_years(text: str) -> list[str]:
    # Dedup while preserving first-seen order — multiple years found is reported as-is, never
    # collapsed to a single guessed year (that collapse is exactly the brief's incident risk).
    seen: list[str] = []
    for match in _YEAR_RE.finditer(text):
        year = match.group(0)
        if year not in seen:
            seen.append(year)
    return seen


def _detect_unit(text: str) -> str | None:
    for pattern, label in _UNIT_PATTERNS:
        if pattern.search(text):
            return label
    return None


def _detect_currency(text: str) -> str | None:
    match = _CURRENCY_SYMBOL_RE.search(text)
    if match:
        return _CURRENCY_BY_SYMBOL.get(match.group(0))
    return None


def _table_columns(block: ParsedBlock) -> list[str] | None:
    if not block.table_cells:
        return None
    header_row = block.table_cells[0]
    looks_like_header = any(cell and not cell.replace(",", "").replace(".", "").lstrip("-$£€% ").isdigit() for cell in header_row if cell)
    if not looks_like_header:
        return None
    return [cell for cell in header_row if cell]


def chunk_type(chunk: Chunk, blocks_by_id: dict[str, ParsedBlock]) -> Literal["table", "narrative"]:
    """002-metadata-based-retrieval T001: a standalone structural label, independent of
    `enrichment_enabled` (unlike `enrich_chunk` below, which is skipped entirely when a class has
    enrichment disabled) -- so `pipeline.py` can call this unconditionally. A tie (a chunk whose
    source blocks include both a table and non-table block) resolves to "table", matching the same
    `has_table` logic `enrich_chunk` already uses. Never reads or touches `chunk.original_text`.
    """
    source_blocks = [blocks_by_id[bid] for bid in chunk.source_block_ids if bid in blocks_by_id]
    has_table = any(b.block_type == "table" for b in source_blocks)
    return "table" if has_table else "narrative"


def enrich_chunk(
    chunk: Chunk, blocks_by_id: dict[str, ParsedBlock], *, company: str | None = None
) -> Chunk:
    """Returns a *new* Chunk with `enrichment` populated — `original_text` is never touched."""
    source_blocks = [blocks_by_id[bid] for bid in chunk.source_block_ids if bid in blocks_by_id]
    has_table = any(b.block_type == "table" for b in source_blocks)

    enrichment: dict[str, str] = {}
    if company:
        enrichment["company"] = company

    years = _detect_years(chunk.original_text)
    if years:
        enrichment["period"] = ", ".join(years)

    unit = _detect_unit(chunk.original_text)
    if unit:
        enrichment["unit"] = unit

    currency = _detect_currency(chunk.original_text)
    if currency:
        enrichment["currency"] = currency

    heading_paths = [tuple(b.heading_path) for b in source_blocks if b.heading_path]
    if heading_paths:
        enrichment["section_path"] = " > ".join(heading_paths[0])

    columns: list[str] = []
    for block in source_blocks:
        if block.block_type == "table":
            cols = _table_columns(block)
            if cols:
                columns = cols
                enrichment["table_title"] = heading_paths[0][-1] if heading_paths else "(untitled table)"
                break
    if columns:
        enrichment["columns"] = ", ".join(columns)

    review_flag = chunk.review_flag
    review_reason = chunk.review_reason
    if has_table and not unit and not years:
        review_flag = True
        review_reason = (
            "Table chunk has no detectable unit or period disclosure — the exact ambiguity the "
            "client brief's incident warns about. Needs human confirmation before trusting any "
            "figure in this chunk at face value."
        )

    return chunk.model_copy(
        update={
            "enrichment": enrichment,
            "review_flag": review_flag,
            "review_reason": review_reason,
        }
    )


def enrich_chunks(
    chunks: list[Chunk], blocks: list[ParsedBlock], *, company: str | None = None
) -> list[Chunk]:
    blocks_by_id = {b.block_id: b for b in blocks}
    return [enrich_chunk(c, blocks_by_id, company=company) for c in chunks]


def contextualize_for_embedding(chunk: Chunk) -> str:
    """Prepends enrichment headers (company/section/table/period) to a chunk's text — tested as a
    candidate fix for the near-duplicate-table retrieval problem in
    experiments/04_evaluate/EVALUATION_FINDINGS.md, and **not currently wired into pipeline.py**:
    run #3 there measured this making Hit Rate@3 *worse* (33% vs. the 50% baseline), not better —
    prepending often-identical section/table-title text across many chunks of the same filing made
    them textually more similar to each other, diluting rather than sharpening the embedding's focus
    on each chunk's actual distinguishing figures. Kept here, tested, as a primitive a future,
    narrower experiment might still reach for (e.g. table_title alone, or query-side rewriting
    instead of document-side) — but pipeline.py embeds `chunk.original_text` directly.
    """
    header_lines = []
    if chunk.enrichment.get("company"):
        header_lines.append(f"Company: {chunk.enrichment['company']}")
    if chunk.enrichment.get("section_path"):
        header_lines.append(f"Section: {chunk.enrichment['section_path']}")
    if chunk.enrichment.get("table_title"):
        header_lines.append(f"Table: {chunk.enrichment['table_title']}")
    if chunk.enrichment.get("period"):
        header_lines.append(f"Period: {chunk.enrichment['period']}")
    if not header_lines:
        return chunk.original_text
    return "\n".join(header_lines) + "\n\n" + chunk.original_text
