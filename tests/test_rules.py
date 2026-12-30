"""Unit tests for the deterministic ID scheme (T009/T010) and classification routing (T017)."""

from folio.classify import classify_document
from folio.document import chunk_id_for, document_id_from_bytes


def test_document_id_depends_only_on_bytes_not_filename():
    pdf_bytes = b"%PDF-1.4 fake content for id test"
    assert document_id_from_bytes(pdf_bytes) == document_id_from_bytes(pdf_bytes)


def test_document_id_changes_if_bytes_change():
    assert document_id_from_bytes(b"version one") != document_id_from_bytes(b"version two")


def test_chunk_id_is_deterministic_for_same_inputs():
    a = chunk_id_for("doc123", "1.0.0", "structure_aware", 5)
    b = chunk_id_for("doc123", "1.0.0", "structure_aware", 5)
    assert a == b


def test_chunk_id_changes_with_manifest_version_bump():
    v1 = chunk_id_for("doc123", "1.0.0", "structure_aware", 5)
    v2 = chunk_id_for("doc123", "1.1.0", "structure_aware", 5)
    assert v1 != v2


def test_chunk_id_changes_with_strategy_or_position():
    base = chunk_id_for("doc123", "1.0.0", "structure_aware", 5)
    assert base != chunk_id_for("doc123", "1.0.0", "recursive", 5)
    assert base != chunk_id_for("doc123", "1.0.0", "structure_aware", 6)


_SIGNALS = {
    "uk_ifrs_annual_report": ["£'000", "IFRS"],
    "us_sec_extract": ["10-K", "SEC"],
}


def test_zero_matching_classes_routes_to_needs_review_not_a_default():
    result = classify_document("A document about neither signal.", _SIGNALS)
    assert result.status == "needs_review"
    assert result.document_class is None
    assert result.reason is not None and "no document class" in result.reason.lower()


def test_multiple_matching_classes_routes_to_needs_review_with_both_named():
    text = "Reported in £'000 per IFRS, also filed as a 10-K with the SEC."
    result = classify_document(text, _SIGNALS)
    assert result.status == "needs_review"
    assert result.document_class is None
    assert set(result.matched_classes) == {"uk_ifrs_annual_report", "us_sec_extract"}
    assert "uk_ifrs_annual_report" in result.reason and "us_sec_extract" in result.reason


def test_exactly_one_matching_class_is_classified_confidently():
    result = classify_document("Figures reported in £'000 under IFRS.", _SIGNALS)
    assert result.status == "classified"
    assert result.document_class == "uk_ifrs_annual_report"
