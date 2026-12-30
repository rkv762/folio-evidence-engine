"""Unit tests for enrich.py — tasks.md T027, spec.md FR-013/FR-014."""

from folio.chunk import chunk
from folio.document import ParsedBlock
from folio.enrich import chunk_type, contextualize_for_embedding, enrich_chunk, enrich_chunks


def _block(block_type, position, text, *, heading_path=None, table_cells=None):
    return ParsedBlock.new(
        document_id="doc1",
        page=1,
        position=position,
        block_type=block_type,
        text=text,
        parser="docling",
        heading_path=heading_path or [],
        table_cells=table_cells,
    )


def test_enrichment_never_mutates_original_text():
    grid = [["Year", "2022", "2021"], ["Recreation", "$ 7,365", "$ 3,818"]]
    table = _block("table", 0, "Year | 2022 | 2021\nRecreation | $ 7,365 | $ 3,818", table_cells=grid)
    chunks = chunk([table], strategy="recursive", document_id="doc1", manifest_version="v1")
    original = chunks[0].original_text

    enriched = enrich_chunks(chunks, [table])

    assert enriched[0].original_text == original


def test_period_and_currency_and_unit_detected_from_table_text():
    grid = [["Year", "2022", "2021"], ["Recreation", "$ 7,365", "$ 3,818"]]
    table = _block(
        "table",
        0,
        "(Dollars in thousands)\nYear | 2022 | 2021\nRecreation | $ 7,365 | $ 3,818",
        table_cells=grid,
    )
    chunks = chunk([table], strategy="recursive", document_id="doc1", manifest_version="v1")

    enriched = enrich_chunks(chunks, [table])

    e = enriched[0].enrichment
    assert "2022" in e["period"] and "2021" in e["period"]
    assert e["currency"] == "USD"
    assert e["unit"] == "$'000"


def test_section_path_comes_from_heading_path():
    heading = _block("heading", 0, "Segment Reporting", heading_path=["Notes", "Segment Reporting"])
    para = _block("paragraph", 1, "Some commentary.", heading_path=["Notes", "Segment Reporting"])
    chunks = chunk([heading, para], strategy="structure_aware", document_id="doc1", manifest_version="v1")

    enriched = enrich_chunks(chunks, [heading, para])

    assert any(c.enrichment.get("section_path") == "Notes > Segment Reporting" for c in enriched)


def test_table_chunk_with_no_unit_or_period_is_flagged_for_review():
    grid = [["Label", "A", "B"], ["Row", "1", "2"]]
    table = _block("table", 0, "Label | A | B\nRow | 1 | 2", table_cells=grid)
    chunks = chunk([table], strategy="recursive", document_id="doc1", manifest_version="v1")

    enriched = enrich_chunks(chunks, [table])

    assert enriched[0].review_flag is True
    assert "ambiguity" in enriched[0].review_reason.lower() or "unit" in enriched[0].review_reason.lower()


def test_table_chunk_with_detected_unit_and_period_is_not_flagged():
    grid = [["Year", "2022"], ["Recreation", "$ 7,365"]]
    table = _block("table", 0, "(Dollars in thousands)\nYear | 2022\nRecreation | $ 7,365", table_cells=grid)
    chunks = chunk([table], strategy="recursive", document_id="doc1", manifest_version="v1")

    enriched = enrich_chunks(chunks, [table])

    assert enriched[0].review_flag is False


def test_enrich_chunk_returns_new_object_not_mutating_input():
    para = _block("paragraph", 0, "Reported in 2022.")
    chunks = chunk([para], strategy="recursive", document_id="doc1", manifest_version="v1")
    original = chunks[0]

    enriched = enrich_chunk(original, {para.block_id: para})

    assert original.enrichment == {}
    assert enriched.enrichment != {}
    assert enriched is not original


def test_contextualize_for_embedding_prepends_headers_but_never_touches_original_text():
    heading = _block("heading", 0, "Significant Customer Relationships", heading_path=["Notes", "Significant Customer Relationships"])
    grid = [["Year", "2022"], ["Charter", "20%"]]
    table = _block(
        "table", 1, "(Dollars in thousands)\nYear | 2022\nCharter | 20%",
        heading_path=["Notes", "Significant Customer Relationships"], table_cells=grid,
    )
    chunks = chunk([heading, table], strategy="structure_aware", document_id="doc1", manifest_version="v1")
    enriched = enrich_chunks(chunks, [heading, table], company="CSG Systems")

    contextualized = contextualize_for_embedding(enriched[0])

    assert "Company: CSG Systems" in contextualized
    assert "Section: Notes > Significant Customer Relationships" in contextualized
    assert contextualized.endswith(enriched[0].original_text)
    assert enriched[0].original_text == chunks[0].original_text  # never mutated


def test_contextualize_for_embedding_falls_back_to_raw_text_with_no_enrichment():
    para = _block("paragraph", 0, "Some unenriched prose with no detectable signals.")
    chunks = chunk([para], strategy="recursive", document_id="doc1", manifest_version="v1")

    assert contextualize_for_embedding(chunks[0]) == chunks[0].original_text


def test_chunk_type_is_table_when_any_source_block_is_a_table():
    grid = [["Year", "2022"], ["Recreation", "$ 7,365"]]
    table = _block("table", 0, "Year | 2022\nRecreation | $ 7,365", table_cells=grid)
    chunks = chunk([table], strategy="recursive", document_id="doc1", manifest_version="v1")
    blocks_by_id = {table.block_id: table}

    assert chunk_type(chunks[0], blocks_by_id) == "table"


def test_chunk_type_is_narrative_when_no_source_block_is_a_table():
    para = _block("paragraph", 0, "Some narrative prose about the business.")
    chunks = chunk([para], strategy="recursive", document_id="doc1", manifest_version="v1")
    blocks_by_id = {para.block_id: para}

    assert chunk_type(chunks[0], blocks_by_id) == "narrative"


def test_chunk_type_ties_toward_table_for_a_mixed_chunk():
    para = _block("paragraph", 0, "A narrative sentence right before a table.")
    grid = [["Year", "2022"], ["Recreation", "$ 7,365"]]
    table = _block("table", 1, "Year | 2022\nRecreation | $ 7,365", table_cells=grid)
    # structure_aware_context is the one strategy that can combine a narrative block and its
    # following table into a single chunk -- exactly the mixed case data-model.md's tie-break covers.
    chunks = chunk(
        [para, table],
        strategy="structure_aware_context",
        document_id="doc1",
        manifest_version="v1",
    )
    mixed = next(c for c in chunks if set(c.source_block_ids) == {para.block_id, table.block_id})
    blocks_by_id = {para.block_id: para, table.block_id: table}

    assert chunk_type(mixed, blocks_by_id) == "table"


def test_chunk_type_never_reads_or_touches_original_text():
    grid = [["Year", "2022"], ["Recreation", "$ 7,365"]]
    table = _block("table", 0, "Year | 2022\nRecreation | $ 7,365", table_cells=grid)
    chunks = chunk([table], strategy="recursive", document_id="doc1", manifest_version="v1")
    blocks_by_id = {table.block_id: table}
    original = chunks[0].original_text

    chunk_type(chunks[0], blocks_by_id)

    assert chunks[0].original_text == original
