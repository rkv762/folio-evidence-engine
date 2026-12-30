"""Context-preservation test suite — tasks.md T026a, spec.md FR-012a/FR-015a.

Run against all three chunking strategies. Each scenario is its own test function (not a single
all-or-nothing test) so one strategy failing one scenario doesn't hide results for the other five,
per FR-015a's own requirement.
"""

import pytest

from folio.chunk import approx_token_count, chunk
from folio.document import ParsedBlock

STRATEGIES = ["recursive", "structure_aware", "parent_child", "structure_aware_context"]


def _block(
    block_type, position, text, *, page=1, heading_path=None, table_cells=None
) -> ParsedBlock:
    return ParsedBlock.new(
        document_id="doc1",
        page=page,
        position=position,
        block_type=block_type,
        text=text,
        parser="docling",
        heading_path=heading_path or [],
        table_cells=table_cells,
    )


def _chunks_for(blocks, strategy, max_tokens=400):
    return chunk(
        blocks,
        strategy=strategy,
        document_id="doc1",
        manifest_version="test",
        max_tokens=max_tokens,
    )


def _retrieval_units(chunks, strategy):
    """The chunks that would actually be searched over.

    parent_child intentionally produces a coarse parent container *and* fine-grained children that
    repeat its content (by design — the parent is expansion context, not a separate search result),
    so "does exactly one chunk contain X" is evaluated over the child/leaf level there, not the
    parent. For the other two strategies every chunk is already a leaf.
    """
    if strategy != "parent_child":
        return chunks
    return [c for c in chunks if c.parent_chunk_id is not None] or chunks


# Scenario 1: a table continuing across a page break (simulated as already merged by
# continuation.py into one ParsedBlock spanning both pages' rows, per chunk.py's documented
# division of responsibility).
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_scenario1_page_spanning_table_stays_in_one_chunk(strategy):
    header_and_page1_rows = [
        ["Year", "2022", "2021"],
        ["Recreation", "7,365", "3,818"],
    ]
    page2_rows_merged_in = header_and_page1_rows + [
        ["Commercial", "74", "74"],
        ["Total", "8,903", "4,024"],
    ]
    table_text = "\n".join(" | ".join(row) for row in page2_rows_merged_in)
    blocks = [_block("table", 0, table_text, table_cells=page2_rows_merged_in)]

    chunks = _retrieval_units(_chunks_for(blocks, strategy), strategy)

    table_chunks = [c for c in chunks if "Total" in c.original_text]
    assert len(table_chunks) == 1
    assert "Year" in table_chunks[0].original_text  # header travels with the data rows
    assert "7,365" in table_chunks[0].original_text
    assert "8,903" in table_chunks[0].original_text


# Scenario 2: a table whose column headings/units appear only once, above several row groups.
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_scenario2_single_header_above_multiple_row_groups_resolves_for_every_group(strategy):
    grid = [
        ["(Dollars in thousands)", "2022", "2021"],
        ["Recreation", "7,365", "3,818"],
        ["Home improvement", "579", "132"],
        ["Commercial", "74", "74"],
    ]
    text = "\n".join(" | ".join(row) for row in grid)
    blocks = [_block("table", 0, text, table_cells=grid)]

    chunks = _retrieval_units(_chunks_for(blocks, strategy), strategy)

    assert len(chunks) == 1
    for row_label in ("Recreation", "Home improvement", "Commercial"):
        assert row_label in chunks[0].original_text
    assert "(Dollars in thousands)" in chunks[0].original_text


# Scenario 3: a long bullet item approaching the chunk-size limit must not be split mid-bullet.
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_scenario3_long_bullet_is_never_split_mid_bullet(strategy):
    long_bullet = (
        "This single bullet point describes, without any sentence break, a long compound "
        "explanation of corporate general and administrative expense drivers including "
        "compensation and benefits increases, professional fees related to litigation, "
        "advertising costs, and corporate administration costs all run together as one clause"
    )
    assert approx_token_count(long_bullet) > 20  # deliberately sizable
    blocks = [_block("paragraph", 0, long_bullet)]

    chunks = _retrieval_units(_chunks_for(blocks, strategy, max_tokens=20), strategy)

    matches = [c for c in chunks if long_bullet in c.original_text]
    assert len(matches) == 1, "the whole bullet must appear intact in exactly one chunk"


# Scenario 4: a section heading immediately followed by a table with no intervening prose.
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_scenario4_heading_stays_with_its_table_not_orphaned(strategy):
    heading = _block("heading", 0, "Interest Expense", heading_path=["Interest Expense"])
    grid = [["Item", "2022", "2021"], ["Property debt interest", "14,717", "14,611"]]
    table = _block(
        "table", 1, "Item | 2022 | 2021\nProperty debt interest | 14,717 | 14,611",
        heading_path=["Interest Expense"], table_cells=grid,
    )

    chunks = _retrieval_units(_chunks_for([heading, table], strategy), strategy)

    heading_only_chunks = [
        c for c in chunks if "Interest Expense" in c.original_text and "14,717" not in c.original_text
    ]
    assert heading_only_chunks == [], "the heading must not be left dangling without its table"
    combined = [c for c in chunks if "Interest Expense" in c.original_text and "14,717" in c.original_text]
    assert len(combined) == 1


# Scenario 5: a footnote/unit disclosure positioned after the table it qualifies.
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_scenario5_footnote_resolvable_from_the_figures_chunk_it_qualifies(strategy):
    grid = [["Recreation", "7,365", "0.4%"]]
    table = _block("table", 0, "Recreation | 7,365 | 0.4%", table_cells=grid)
    footnote = _block("footnote", 1, "(Dollars in thousands, unless otherwise noted)")

    chunks = _retrieval_units(_chunks_for([table, footnote], strategy), strategy)

    matches = [
        c
        for c in chunks
        if "7,365" in c.original_text and "Dollars in thousands" in c.original_text
    ]
    assert len(matches) == 1, "footnote must be resolvable from the same chunk as the figures"


# Scenario 6: a dense prose paragraph whose natural chunk-size cutoff would fall mid-sentence.
@pytest.mark.parametrize("strategy", STRATEGIES)
def test_scenario6_boundary_moves_to_sentence_end_not_mid_sentence(strategy):
    sentences = [
        "Total revenue was $76.65 million for the year ended December 31, 2022.",
        "The increase in rental revenues of $14.83 million is primarily a result of the acquisition.",
        "Total operating expenses were $54.65 million for the same period.",
        "The increases are primarily a result of the acquisition as well.",
    ]
    text = " ".join(sentences)
    blocks = [_block("paragraph", 0, text)]

    chunks = _retrieval_units(_chunks_for(blocks, strategy, max_tokens=15), strategy)

    assert len(chunks) > 1, "this paragraph should actually need more than one chunk"
    for c in chunks:
        stripped = c.original_text.strip()
        assert stripped.endswith((".", "!", "?")), (
            f"chunk does not end on a sentence boundary: {stripped!r}"
        )
    # every sentence must appear whole in exactly one chunk, never split across two
    for sentence in sentences:
        matches = [c for c in chunks if sentence in c.original_text]
        assert len(matches) == 1, f"sentence split or missing: {sentence!r}"


# structure_aware_context (experiments/04_evaluate/EVALUATION_FINDINGS.md run #7): a table's own
# chunk should carry a bit of its immediately preceding same-section narrative, not stand alone with
# nothing but table boilerplate, so its embedding has more than just numbers to be distinguished by.
def test_structure_aware_context_prepends_preceding_narrative_onto_a_table_chunk():
    heading = _block(
        "heading", 0, "Customer Concentration", heading_path=["Notes", "Customer Concentration"]
    )
    narrative = _block(
        "paragraph",
        1,
        "Charter Communications accounted for a significant portion of revenue in 2022.",
        heading_path=["Notes", "Customer Concentration"],
    )
    grid = [["Customer", "% of Revenue"], ["Charter", "20%"]]
    table = _block(
        "table",
        2,
        "Customer | % of Revenue\nCharter | 20%",
        heading_path=["Notes", "Customer Concentration"],
        table_cells=grid,
    )

    chunks = chunk(
        [heading, narrative, table],
        strategy="structure_aware_context",
        document_id="doc1",
        manifest_version="test",
    )

    table_chunk = next(c for c in chunks if "Charter | 20%" in c.original_text)
    assert "Charter Communications accounted for" in table_chunk.original_text


def test_structure_aware_context_with_zero_sentences_matches_plain_structure_aware():
    blocks = [
        _block("paragraph", 0, "Some narrative.", heading_path=["Notes"]),
        _block("table", 1, "A | B\n1 | 2", heading_path=["Notes"], table_cells=[["A", "B"], ["1", "2"]]),
    ]

    plain = chunk(blocks, strategy="structure_aware", document_id="doc1", manifest_version="test")
    from folio.chunk import chunk_structure_aware_context

    context_zero = chunk_structure_aware_context(
        blocks, document_id="doc1", manifest_version="test", table_context_sentences=0
    )

    assert [c.original_text for c in plain] == [c.original_text for c in context_zero]


def test_parent_child_splits_a_section_larger_than_parent_max_tokens_into_several_parents():
    """Real-world regression: a us_sec_10k_filing filing's top-level section was large enough that
    chunk_parent_child() produced exactly one giant, unbounded parent chunk per section regardless
    of parent_max_tokens — its own docstring says a section larger than parent_max_tokens should
    become *several* parent chunks, but the code flattened _pack()'s already-correctly-sized groups
    back into one before building chunks, silently discarding the split. One such parent chunk's
    metadata exceeded Pinecone's real per-vector size limit in production.
    """
    from folio.chunk import chunk_parent_child

    # Each paragraph is ~250 tokens (1000 chars // 4); 10 of them under one heading is ~2500
    # tokens, comfortably over a parent_max_tokens of 1000 -- forcing at least 2 parent chunks.
    blocks = [
        _block("paragraph", i, ("x" * 1000), heading_path=["Item 7"])
        for i in range(10)
    ]

    chunks = chunk_parent_child(
        blocks, document_id="doc1", manifest_version="test", max_tokens=400, parent_max_tokens=1000
    )

    parents = [c for c in chunks if c.parent_chunk_id is None]
    children = [c for c in chunks if c.parent_chunk_id is not None]

    assert len(parents) > 1, "a section far larger than parent_max_tokens must split into several parents"
    for p in parents:
        # A small tolerance over parent_max_tokens for join-separator overhead in the approximate
        # (chars // 4) token count -- the regression this guards against is one unbounded parent
        # spanning the *whole* section (~2500 tokens here), not a few tokens of rounding.
        assert p.token_count <= 1000 + 10, f"parent chunk exceeds parent_max_tokens: {p.token_count}"
    assert len(children) > 0
    # Every child's parent_chunk_id must point at a parent chunk that actually exists.
    parent_ids = {p.chunk_id for p in parents}
    assert all(c.parent_chunk_id in parent_ids for c in children)
