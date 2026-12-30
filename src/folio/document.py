"""Core data models shared across the pipeline (plan.md LLD §2/§4/§5, spec.md Key Entities)."""

from __future__ import annotations

import hashlib
from typing import Literal

from pydantic import BaseModel, Field


def _hash(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()


def document_id_from_bytes(pdf_bytes: bytes) -> str:
    """FR-025: stable regardless of filename — content hash only."""
    return hashlib.sha256(pdf_bytes).hexdigest()


def chunk_id_for(document_id: str, manifest_version: str, strategy: str, position: int) -> str:
    """FR-025/SC-004: same inputs always yield the same id, so reprocessing never duplicates."""
    return _hash(document_id, manifest_version, strategy, str(position))


class ParsedBlock(BaseModel):
    """One unit of a parser's output — plan.md LLD §2."""

    block_id: str
    document_id: str
    page: int = Field(ge=1)
    position: int = Field(ge=0)
    block_type: Literal["paragraph", "table", "heading", "footnote"]
    text: str
    table_cells: list[list[str | None]] | None = None
    heading_path: list[str] = Field(default_factory=list)
    parser: Literal["docling", "pdfplumber"]
    warnings: list[str] = Field(default_factory=list)

    @classmethod
    def new(
        cls,
        *,
        document_id: str,
        page: int,
        position: int,
        block_type: Literal["paragraph", "table", "heading", "footnote"],
        text: str,
        parser: Literal["docling", "pdfplumber"],
        table_cells: list[list[str | None]] | None = None,
        heading_path: list[str] | None = None,
        warnings: list[str] | None = None,
    ) -> ParsedBlock:
        block_id = _hash(document_id, str(page), str(position))
        return cls(
            block_id=block_id,
            document_id=document_id,
            page=page,
            position=position,
            block_type=block_type,
            text=text,
            table_cells=table_cells,
            heading_path=heading_path or [],
            parser=parser,
            warnings=warnings or [],
        )


class Chunk(BaseModel):
    """A retrieval unit built from one or more parsed blocks — plan.md LLD §4."""

    chunk_id: str
    source_block_ids: list[str]
    strategy: Literal["recursive", "structure_aware", "parent_child", "structure_aware_context"]
    original_text: str
    enrichment: dict[str, str] = Field(default_factory=dict)
    token_count: int
    review_flag: bool = False
    review_reason: str | None = None
    parent_chunk_id: str | None = None  # only set by the parent_child strategy


class Filing(BaseModel):
    """A source PDF — spec.md Key Entities."""

    document_id: str
    filename: str
    document_class: str | None = None
    page_count: int
    status: Literal["discovered", "classified", "needs_review", "processing", "completed", "failed"]


class DocumentClass(BaseModel):
    """A named group of filings sharing a layout — spec.md Key Entities."""

    name: str
    matching_signals: list[str]
    status: Literal["draft", "approved"] = "draft"
    justifying_experiment: str | None = None


class Record(BaseModel):
    """What is actually stored in the vector store — spec.md Key Entities."""

    record_id: str  # == chunk_id, 1:1 with what's upserted
    document_id: str
    manifest_version: str
    filename: str
    page_start: int
    page_end: int
    # SC-003: every stored record carries source attribution — never None, "" when a filing's
    # structure genuinely has no heading above this chunk (e.g. leading narrative before the first
    # heading) rather than silently omitting the field.
    section: str = ""
    position: int


class Experiment(BaseModel):
    """One parsing/chunking/enrichment configuration run — spec.md Key Entities."""

    name: str
    document_class: str
    parser: Literal["docling", "pdfplumber"]
    chunking_strategy: Literal[
        "recursive", "structure_aware", "parent_child", "structure_aware_context"
    ]
    enrichment_enabled: bool
    namespace: str
