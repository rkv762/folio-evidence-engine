"""Document classification by content signal — spec.md FR-003/FR-004, Constitution Principle VIII.

Classification never guesses: a filing matching zero classes or more than one is routed to
`needs_review` with a stated reason, rather than silently defaulted to "whatever class looks closest."
The actual classes and their signals are an experiment outcome (tasks.md T018) — this module only
implements the *rule* (exactly-one-match-required), not any specific class's signal list.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass
class ClassificationResult:
    status: Literal["classified", "needs_review"]
    document_class: str | None
    matched_classes: list[str] = field(default_factory=list)
    reason: str | None = None


def classify_document(text: str, class_signals: dict[str, list[str]]) -> ClassificationResult:
    """Match `text` (a filing's extracted content, not its filename) against each class's signals.

    `class_signals` maps a document-class name to a list of plain substrings; a class matches if
    **any** of its signals appears in `text` (case-insensitive). Exactly one matching class is
    required for a confident classification.
    """
    haystack = text.lower()
    matched = [
        class_name
        for class_name, signals in class_signals.items()
        if any(signal.lower() in haystack for signal in signals)
    ]

    if len(matched) == 1:
        return ClassificationResult(
            status="classified", document_class=matched[0], matched_classes=matched
        )

    if len(matched) == 0:
        return ClassificationResult(
            status="needs_review",
            document_class=None,
            matched_classes=matched,
            reason="No document class's signals matched this filing's content.",
        )

    return ClassificationResult(
        status="needs_review",
        document_class=None,
        matched_classes=matched,
        reason=(
            "Filing matched more than one document class's signals "
            f"({', '.join(sorted(matched))}) — classification is ambiguous, not defaulted."
        ),
    )
