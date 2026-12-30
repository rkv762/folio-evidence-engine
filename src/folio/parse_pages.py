"""Parser adapters: Docling and pdfplumber, both producing the common ParsedBlock output.

Per plan.md's Technical Context and FR-005/FR-008 (spec.md), these are the two parsers compared in
the experiment lab (tasks.md Phase 3/US2) — neither is "the" parser; `classify.py`/`config/manifest.json`
pick per document class based on the comparison in experiments/02_parse.

Known, documented limitation of the pdfplumber adapter (see experiments/02_parse/PARSER_FINDINGS.md):
pdfplumber's per-page API does not give a single reliable reading-order stream the way Docling's layout
model does. This adapter extracts all non-table text as one paragraph block, then appends each detected
table as its own block, in top-to-bottom order by vertical position — it does **not** interleave a table
between the paragraphs that precede/follow it on the source page. Every block produced this way carries a
warning saying so, rather than silently presenting an approximate reading order as if it were exact.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import pdfplumber
from docling.document_converter import DocumentConverter
from docling_core.types.doc import DocItemLabel

from .document import ParsedBlock

_DOCLING_HEADING_LABELS = {DocItemLabel.TITLE, DocItemLabel.SECTION_HEADER}
_DOCLING_FOOTNOTE_LABELS = {DocItemLabel.FOOTNOTE, DocItemLabel.PAGE_FOOTER}
_DOCLING_SKIP_LABELS = {
    DocItemLabel.PAGE_HEADER,
    DocItemLabel.PICTURE,
    DocItemLabel.CHART,
    DocItemLabel.MARKER,
    DocItemLabel.TRACK,
}


def _docling_block_type(label: DocItemLabel) -> Literal["paragraph", "table", "heading", "footnote"]:
    if label == DocItemLabel.TABLE:
        return "table"
    if label in _DOCLING_HEADING_LABELS:
        return "heading"
    if label in _DOCLING_FOOTNOTE_LABELS:
        return "footnote"
    return "paragraph"


def parse_with_docling(pdf_path: Path | str, document_id: str) -> list[ParsedBlock]:
    """Parser A (FR-005): layout/table-model-based parsing via Docling."""
    converter = DocumentConverter()
    result = converter.convert(str(pdf_path))
    doc = result.document

    blocks: list[ParsedBlock] = []
    position = 0
    current_heading_path: list[str] = []

    for item, _level in doc.iterate_items():
        label = getattr(item, "label", None)
        if label in _DOCLING_SKIP_LABELS:
            continue

        prov = item.prov[0] if getattr(item, "prov", None) else None
        page_no = prov.page_no if prov is not None else 1

        block_type = _docling_block_type(label)

        if block_type == "heading":
            heading_text = getattr(item, "text", "") or ""
            current_heading_path = [*current_heading_path[:0], heading_text]

        if label == DocItemLabel.TABLE:
            df = item.export_to_dataframe(doc=doc)
            # export_to_dataframe() puts the header row in df.columns, not df.values — using only
            # .values silently drops the column headers (the exact NT2 failure mode documented in
            # experiments/02_parse/PARSER_FINDINGS.md for pdfplumber, found here in this adapter
            # instead). The header row must be prepended so it travels with the data (FR-012a).
            header_row = [str(c) for c in df.columns]
            table_cells = [header_row] + df.values.tolist()
            text = "\n".join(" | ".join(str(c) for c in row) for row in table_cells)
            blocks.append(
                ParsedBlock.new(
                    document_id=document_id,
                    page=page_no,
                    position=position,
                    block_type="table",
                    text=text,
                    table_cells=table_cells,
                    heading_path=list(current_heading_path),
                    parser="docling",
                )
            )
        else:
            text = getattr(item, "text", "") or ""
            if not text.strip():
                continue
            blocks.append(
                ParsedBlock.new(
                    document_id=document_id,
                    page=page_no,
                    position=position,
                    block_type=block_type,
                    text=text,
                    heading_path=list(current_heading_path),
                    parser="docling",
                )
            )
        position += 1

    return blocks


_READING_ORDER_WARNING = (
    "pdfplumber adapter: table position is approximate (appended after page text in vertical "
    "order), not interleaved into exact reading order — see parse_pages.py module docstring"
)


def parse_with_pdfplumber(pdf_path: Path | str, document_id: str) -> list[ParsedBlock]:
    """Parser B (FR-008): position-based text-layer parsing via pdfplumber."""
    blocks: list[ParsedBlock] = []
    position = 0

    with pdfplumber.open(str(pdf_path)) as pdf:
        for page_index, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                blocks.append(
                    ParsedBlock.new(
                        document_id=document_id,
                        page=page_index,
                        position=position,
                        block_type="paragraph",
                        text=text,
                        parser="pdfplumber",
                        warnings=[_READING_ORDER_WARNING],
                    )
                )
                position += 1

            for table in page.extract_tables():
                if not table or len(table) < 2:
                    continue
                grid = [[cell for cell in row] for row in table]
                rendered = "\n".join(
                    " | ".join("" if c is None else str(c) for c in row) for row in grid
                )
                warnings = [_READING_ORDER_WARNING]
                if not any(row and row[0] for row in grid[:1]):
                    warnings.append(
                        "possible missing/incomplete header row — first row has an empty first cell"
                    )
                blocks.append(
                    ParsedBlock.new(
                        document_id=document_id,
                        page=page_index,
                        position=position,
                        block_type="table",
                        text=rendered,
                        table_cells=grid,
                        parser="pdfplumber",
                        warnings=warnings,
                    )
                )
                position += 1

    return blocks


def parse(
    pdf_path: Path | str, document_id: str, *, parser: Literal["docling", "pdfplumber"]
) -> list[ParsedBlock]:
    """Dispatch to the requested parser — the only entry point `pipeline.py`/`classify.py` should call."""
    if parser == "docling":
        return parse_with_docling(pdf_path, document_id)
    if parser == "pdfplumber":
        return parse_with_pdfplumber(pdf_path, document_id)
    raise ValueError(f"Unknown parser: {parser!r}")


def render_page_image(
    pdf_path: Path | str, page: int, *, output_path: Path | str, scale: float = 2.0
) -> Path:
    """T048/US4: render one 1-indexed page to a PNG for `folio trace` — so a reviewer can inspect
    the actual source layout, not just the text a parser extracted from it.
    """
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        if not 1 <= page <= len(pdf):
            raise ValueError(f"page {page} is out of range for a {len(pdf)}-page document")
        bitmap = pdf[page - 1].render(scale=scale)
        image = bitmap.to_pil()
    finally:
        pdf.close()

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path)
    return output_path
