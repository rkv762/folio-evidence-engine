"""Smoke tests for parse_pages.py adapters (tasks.md T021/T022)."""

from pathlib import Path

from folio.document import document_id_from_bytes
from folio.parse_pages import parse_with_docling, parse_with_pdfplumber, render_page_image

FIXTURE = Path(__file__).parent / "fixtures" / "medallion_p7.pdf"


def _doc_id() -> str:
    return document_id_from_bytes(FIXTURE.read_bytes())


def test_docling_finds_table_and_footnotes():
    blocks = parse_with_docling(FIXTURE, _doc_id())
    table_blocks = [b for b in blocks if b.block_type == "table"]
    footnote_blocks = [b for b in blocks if b.block_type == "footnote"]
    assert len(table_blocks) >= 1
    assert all(b.table_cells for b in table_blocks)
    assert any("7,365" in b.text and "0.4%" in b.text for b in table_blocks)
    assert footnote_blocks or any("Less than 0.1%" in b.text for b in blocks)


def test_docling_table_keeps_its_header_row_not_just_dataframe_values():
    """Regression test: export_to_dataframe() puts the header in df.columns, not df.values — an
    earlier version of this adapter used only .values and silently dropped the column headers
    (the exact FR-012a/NT2 failure mode this project exists to avoid)."""
    blocks = parse_with_docling(FIXTURE, _doc_id())
    the_90_days_table = next(b for b in blocks if "7,365" in b.text)
    assert the_90_days_table.table_cells[0][0] == "(Dollars in thousands)"
    assert any("2022" in str(cell) for cell in the_90_days_table.table_cells[0])
    assert any("2021" in str(cell) for cell in the_90_days_table.table_cells[0])


def test_pdfplumber_table_has_no_blank_ids_and_carries_reading_order_warning():
    blocks = parse_with_pdfplumber(FIXTURE, _doc_id())
    assert blocks
    assert all(b.block_id for b in blocks)
    table_blocks = [b for b in blocks if b.block_type == "table"]
    assert table_blocks
    assert any("reading order" in w for b in blocks for w in b.warnings)


def test_block_ids_are_deterministic():
    blocks_a = parse_with_pdfplumber(FIXTURE, _doc_id())
    blocks_b = parse_with_pdfplumber(FIXTURE, _doc_id())
    assert [b.block_id for b in blocks_a] == [b.block_id for b in blocks_b]


def test_render_page_image_writes_a_png(tmp_path):
    """T048/US4: `folio trace` needs a real image file it can point a reviewer at."""
    output_path = tmp_path / "render.png"

    result = render_page_image(FIXTURE, 1, output_path=output_path)

    assert result == output_path
    assert output_path.exists()
    assert output_path.stat().st_size > 0


def test_render_page_image_rejects_an_out_of_range_page(tmp_path):
    try:
        render_page_image(FIXTURE, 99, output_path=tmp_path / "render.png")
        raise AssertionError("expected a ValueError for an out-of-range page")
    except ValueError as exc:
        assert "out of range" in str(exc)
