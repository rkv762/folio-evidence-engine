"""Three chunking strategies, all context-preserving by construction — spec.md FR-012/FR-012a,
plan.md LLD §4, tasks.md T026/T026a.

The context-preservation guarantee (FR-012a) comes from one shared idea used by all three strategies:
blocks are first grouped into **atomic units** that a chunk boundary is never allowed to cut through —
a table (headers travel with it by construction, since parse_pages.py/continuation.py already produced
one ParsedBlock per logical table, page-spanning or not), a sentence, and a footnote fused onto whichever
content block it directly follows. The three strategies differ only in how they *pack* those atomic units
into chunks, never in whether they split one.

Token counts here are an approximation (chars // 4) — a stand-in until the real embedding model's
tokenizer is wired in at T037; this is flagged, not presented as exact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from .document import Chunk, ParsedBlock, chunk_id_for

Strategy = Literal["recursive", "structure_aware", "parent_child", "structure_aware_context"]

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def approx_token_count(text: str) -> int:
    """Rough stand-in for a real tokenizer — see module docstring."""
    return max(1, len(text) // 4)


def _split_sentences(text: str) -> list[str]:
    """Naive sentence splitter (doesn't handle abbreviations like 'No.' perfectly) — adequate for
    deciding *where a chunk boundary may fall*, not for anything that needs linguistic precision.
    """
    parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(text.strip()) if p.strip()]
    return parts or ([text] if text.strip() else [])


@dataclass
class _Unit:
    """An atomic group of content a chunk boundary must never cut through."""

    block_ids: list[str]
    text: str
    heading_path: tuple[str, ...]
    is_heading_only: bool = False
    token_count: int = field(default=0)

    def __post_init__(self) -> None:
        if not self.token_count:
            self.token_count = approx_token_count(self.text)


def _build_units(blocks: list[ParsedBlock], *, table_context_sentences: int = 0) -> list[_Unit]:
    """`table_context_sentences` (experiments/04_evaluate/EVALUATION_FINDINGS.md's run #6 recommended
    fix): when > 0, prepends up to that many of the most recent same-section narrative sentences onto
    a table unit's own text. Docling's clean, uniformly-formatted tables share so much boilerplate
    structure across different tables in the same filing that their embeddings become hard to tell
    apart (the root cause traced across this whole file's experiments); a table packed alone with no
    surrounding narrative has nothing *but* that boilerplate to be embedded from. The narrative
    sentences stay in the stream as their own units too — this is deliberate, precedented duplication
    (`parent_child` already duplicates content between parent/child), not a replacement for them.
    """
    units: list[_Unit] = []
    recent_narrative: list[_Unit] = []  # same-heading_path narrative sentences seen so far

    for block in blocks:
        heading_path = tuple(block.heading_path)

        if block.block_type == "footnote" and units:
            # (FR-015a scenario 5) fuse onto the immediately preceding unit rather than starting a
            # new one, so the footnote/unit disclosure is resolvable from the same chunk as the
            # figures it qualifies.
            prev = units[-1]
            prev.text = f"{prev.text}\n{block.text}"
            prev.block_ids.append(block.block_id)
            prev.token_count = approx_token_count(prev.text)
            continue

        if block.block_type == "table":
            # Atomic: the whole table (however many pages it was merged from by continuation.py)
            # travels as one unit — its header never separates from its rows (FR-015a scenarios 1/2).
            context = [u for u in recent_narrative if u.heading_path == heading_path]
            context = context[-table_context_sentences:] if table_context_sentences else []
            text = "\n".join([u.text for u in context] + [block.text]) if context else block.text
            units.append(_Unit(block_ids=[block.block_id], text=text, heading_path=heading_path))
            continue

        if block.block_type == "heading":
            units.append(
                _Unit(
                    block_ids=[block.block_id],
                    text=block.text,
                    heading_path=heading_path,
                    is_heading_only=True,
                )
            )
            continue

        # paragraph: split into sentence-level sub-units so later packing can cut between sentences
        # but never inside one (FR-015a scenarios 3/6).
        for sentence in _split_sentences(block.text):
            unit = _Unit(block_ids=[block.block_id], text=sentence, heading_path=heading_path)
            units.append(unit)
            if table_context_sentences:
                recent_narrative.append(unit)

    return units


def _pack(
    units: list[_Unit], *, max_tokens: int, close_on_heading_path_change: bool
) -> list[list[_Unit]]:
    """Greedy packer shared by all strategies. Never splits a unit; never leaves a heading-only unit
    as the last thing in a chunk when more content follows (it is carried into the next chunk instead,
    so a heading is never orphaned away from what it introduces — FR-015a scenario 4).
    """
    groups: list[list[_Unit]] = []
    current: list[_Unit] = []
    current_tokens = 0
    current_heading_path: tuple[str, ...] | None = None

    for i, unit in enumerate(units):
        starts_new_section = (
            close_on_heading_path_change
            and current
            and current_heading_path is not None
            and unit.heading_path != current_heading_path
        )
        would_overflow = current and current_tokens + unit.token_count > max_tokens

        if current and (starts_new_section or would_overflow):
            # Don't close right after a heading-only unit if this unit would be its content —
            # pull it in instead of orphaning the heading (look back, not look ahead, so this
            # still respects would_overflow/starts_new_section for everything else).
            if current[-1].is_heading_only:
                current.append(unit)
                current_tokens += unit.token_count
                continue
            groups.append(current)
            current = []
            current_tokens = 0

        current.append(unit)
        current_tokens += unit.token_count
        current_heading_path = unit.heading_path

    if current:
        groups.append(current)

    return groups


def _units_to_chunks(
    groups: list[list[_Unit]],
    *,
    document_id: str,
    manifest_version: str,
    strategy: Strategy,
    parent_chunk_id: str | None = None,
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for position, group in enumerate(groups):
        text = "\n\n".join(u.text for u in group)
        block_ids = [bid for u in group for bid in u.block_ids]
        chunks.append(
            Chunk(
                chunk_id=chunk_id_for(document_id, manifest_version, strategy, position),
                source_block_ids=block_ids,
                strategy=strategy,
                original_text=text,
                token_count=approx_token_count(text),
                parent_chunk_id=parent_chunk_id,
            )
        )
    return chunks


def chunk_recursive(
    blocks: list[ParsedBlock], *, document_id: str, manifest_version: str, max_tokens: int = 400
) -> list[Chunk]:
    """Fixed-size/recursive baseline — packs atomic units up to `max_tokens`, no section awareness."""
    units = _build_units(blocks)
    groups = _pack(units, max_tokens=max_tokens, close_on_heading_path_change=False)
    return _units_to_chunks(
        groups, document_id=document_id, manifest_version=manifest_version, strategy="recursive"
    )


def chunk_structure_aware(
    blocks: list[ParsedBlock], *, document_id: str, manifest_version: str, max_tokens: int = 400
) -> list[Chunk]:
    """Closes a chunk at every heading-path change as well as the size budget, so a section's own
    heading+content is never silently fused with the next section's.
    """
    units = _build_units(blocks)
    groups = _pack(units, max_tokens=max_tokens, close_on_heading_path_change=True)
    return _units_to_chunks(
        groups,
        document_id=document_id,
        manifest_version=manifest_version,
        strategy="structure_aware",
    )


def chunk_structure_aware_context(
    blocks: list[ParsedBlock],
    *,
    document_id: str,
    manifest_version: str,
    max_tokens: int = 400,
    table_context_sentences: int = 2,
) -> list[Chunk]:
    """Same as `chunk_structure_aware`, except each table unit's own text is prepended with up to
    `table_context_sentences` of the narrative immediately preceding it under the same heading —
    see `_build_units`'s docstring for why. Targets the root cause this file's experiments traced
    (near-duplicate table boilerplate across a filing) without changing table extraction fidelity.
    """
    units = _build_units(blocks, table_context_sentences=table_context_sentences)
    groups = _pack(units, max_tokens=max_tokens, close_on_heading_path_change=True)
    return _units_to_chunks(
        groups,
        document_id=document_id,
        manifest_version=manifest_version,
        strategy="structure_aware_context",
    )


def chunk_parent_child(
    blocks: list[ParsedBlock],
    *,
    document_id: str,
    manifest_version: str,
    max_tokens: int = 400,
    parent_max_tokens: int = 2000,
) -> list[Chunk]:
    """One coarse "parent" chunk per top-level heading section (broad context), plus fine-grained
    "child" chunks within it (precise retrieval units), each tagged with its parent's chunk_id.
    """
    units = _build_units(blocks)

    # Bucket by the top-level heading only (heading_path[0], or "" if none) to form parent sections.
    buckets: dict[str, list[_Unit]] = {}
    bucket_order: list[str] = []
    for unit in units:
        key = unit.heading_path[0] if unit.heading_path else ""
        if key not in buckets:
            buckets[key] = []
            bucket_order.append(key)
        buckets[key].append(unit)

    all_chunks: list[Chunk] = []
    parent_position = 0
    for key in bucket_order:
        bucket_units = buckets[key]
        # A parent section may itself need multiple parent chunks if it's larger than
        # parent_max_tokens — each gets its own children packed from its own units only, so a
        # parent chunk's size is always bounded by parent_max_tokens, never by the whole section.
        parent_groups = _pack(
            bucket_units, max_tokens=parent_max_tokens, close_on_heading_path_change=False
        )
        for parent_units in parent_groups:
            parent_chunks = _units_to_chunks(
                [parent_units],
                document_id=document_id,
                manifest_version=f"{manifest_version}:parent",
                strategy="parent_child",
            )
            if not parent_chunks:
                continue
            parent_chunk = parent_chunks[0]
            # Re-derive a stable id scoped to this group's position among parents, not the shared
            # placeholder above (avoids collisions when several parent groups exist).
            parent_chunk = parent_chunk.model_copy(
                update={
                    "chunk_id": chunk_id_for(
                        document_id, manifest_version, "parent_child:parent", parent_position
                    )
                }
            )
            all_chunks.append(parent_chunk)

            child_groups = _pack(
                parent_units, max_tokens=max_tokens, close_on_heading_path_change=True
            )
            child_chunks = _units_to_chunks(
                child_groups,
                document_id=document_id,
                manifest_version=f"{manifest_version}:child:{parent_position}",
                strategy="parent_child",
                parent_chunk_id=parent_chunk.chunk_id,
            )
            all_chunks.extend(child_chunks)
            parent_position += 1

    return all_chunks


_STRATEGY_FUNCS = {
    "recursive": chunk_recursive,
    "structure_aware": chunk_structure_aware,
    "parent_child": chunk_parent_child,
    "structure_aware_context": chunk_structure_aware_context,
}


def chunk(
    blocks: list[ParsedBlock],
    *,
    strategy: Strategy,
    document_id: str,
    manifest_version: str,
    max_tokens: int = 400,
) -> list[Chunk]:
    """Dispatch to the requested strategy — the only entry point other modules should call."""
    return _STRATEGY_FUNCS[strategy](
        blocks, document_id=document_id, manifest_version=manifest_version, max_tokens=max_tokens
    )
