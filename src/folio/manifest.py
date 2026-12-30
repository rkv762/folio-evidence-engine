"""Configuration registry (manifest) loader/validator — plan.md LLD §7, FR-024.

A document class's configuration is usable in production only once `status` is `"approved"` and it
points to the experiment that justifies it (Constitution Principle VIII/IX). Loading a manifest never
fails on a draft entry — draft classes are normal mid-lab state — but *using* one for ingestion does.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class ManifestEntry(BaseModel):
    document_class: str
    status: Literal["draft", "approved"] = "draft"
    parser: Literal["docling", "pdfplumber"] | None = None
    chunking_strategy: (
        Literal["recursive", "structure_aware", "parent_child", "structure_aware_context"] | None
    ) = None
    max_tokens: int = 400
    enrichment_enabled: bool = True
    justifying_experiment: str | None = None
    namespace: str | None = None


class ManifestNotApprovedError(Exception):
    """Raised when production code tries to use a document class whose config is not approved."""


class ManifestMissingProofError(Exception):
    """Raised when an entry claims `approved` but has no `justifying_experiment` pointer (FR-024)."""


class Manifest(BaseModel):
    version: str
    classes: dict[str, ManifestEntry] = Field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | str) -> Manifest:
        data = json.loads(Path(path).read_text())
        manifest = cls.model_validate(data)
        for name, entry in manifest.classes.items():
            if entry.status == "approved" and not entry.justifying_experiment:
                raise ManifestMissingProofError(
                    f"Document class {name!r} is marked approved but has no justifying_experiment "
                    "pointer — Constitution Principle VIII/IX requires every approved config to be "
                    "traceable to the experiment that justifies it."
                )
        return manifest

    def approved_entry(self, document_class: str) -> ManifestEntry:
        """The only way production code (pipeline.py) should read a class's config.

        Raises rather than silently falling back to a default, per FR-024.
        """
        entry = self.classes.get(document_class)
        if entry is None:
            raise ManifestNotApprovedError(
                f"No manifest entry for document class {document_class!r}."
            )
        if entry.status != "approved":
            raise ManifestNotApprovedError(
                f"Document class {document_class!r} is {entry.status!r}, not approved — it cannot "
                "be used for production ingestion yet."
            )
        return entry
