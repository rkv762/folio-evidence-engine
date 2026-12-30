"""Locks in the real T018 classification finding (experiments/01_explore/DOCUMENT_CLASSES.md)
against all 10 actually-supplied filings, so a future change to classify.py or
config/class_signals.json can't silently reintroduce the false positive documented there
(Weis Markets' own MD&A prose mentioning "Form 10-K" and "Securities and Exchange Commission").

Skipped if the raw filings aren't present on disk (they're git-ignored — artifacts/raw_pdfs/).
"""

import glob
import json
from pathlib import Path

import pdfplumber
import pytest

from folio.classify import classify_document

CLASS_SIGNALS = json.loads(Path("config/class_signals.json").read_text())

EXPECTED_CLASS = {
    "ARCA_Biopharma_Annual_Report.pdf": "us_sec_10k_filing",
    "Atreca_Annual_Report.pdf": "us_sec_10k_filing",
    "Trinity_Place_Holdings_Annual_Report.pdf": "us_sec_10k_filing",
    "Wheeler_REIT_Annual_Report.pdf": "us_sec_10k_filing",
    "Armadale_Capital_Annual_Report.pdf": "uk_annual_report_accounts",
    "BCB_Bancorp_Financial_Research_Extract_source_pages_29-74.pdf": "mdna_extract",
    "CSG_Systems_International_Financial_Research_Extract_source_pages_25-70.pdf": "mdna_extract",
    "Incyte_Financial_Research_Extract_source_pages_68-122.pdf": "mdna_extract",
    "Medallion_Financial_Financial_Research_Extract_source_pages_37-55_and_67-101.pdf": "mdna_extract",
    "Weis_Markets_Financial_Research_Extract_source_pages_13-43.pdf": "mdna_extract",
}

# Only the 10 originally-supplied filings — not a blind glob of artifacts/raw_pdfs/, which also
# holds the T047/SC-006 validation filing (First_Keystone_Corporation_Annual_Report.pdf, added
# later, genuinely expected to *not* classify — see test_eleventh_filing_... below).
RAW_PDFS = sorted(
    p for p in glob.glob("artifacts/raw_pdfs/*.pdf") if Path(p).name in EXPECTED_CLASS
)


@pytest.mark.skipif(not RAW_PDFS, reason="artifacts/raw_pdfs/ not present (git-ignored source filings)")
@pytest.mark.parametrize("pdf_path", RAW_PDFS, ids=lambda p: Path(p).name)
def test_each_supplied_filing_classifies_correctly_and_unambiguously(pdf_path):
    name = Path(pdf_path).name
    with pdfplumber.open(pdf_path) as pdf:
        page1_text = pdf.pages[0].extract_text() or ""

    result = classify_document(page1_text, CLASS_SIGNALS)

    assert result.status == "classified", (
        f"{name} did not classify unambiguously: {result.reason}"
    )
    assert result.document_class == EXPECTED_CLASS[name]


@pytest.mark.skipif(
    not Path("artifacts/raw_pdfs/First_Keystone_Corporation_Annual_Report.pdf").exists(),
    reason="artifacts/raw_pdfs/ not present (git-ignored source filings)",
)
def test_eleventh_filing_outside_the_original_10_routes_to_needs_review():
    """Locks in the real T047/SC-006 finding (reports/1_classification_and_configuration.md §5):
    a real, public 11th filing (First Keystone Corporation's FY2024 10-K) correctly routes to
    needs_review rather than being force-matched, because this specific PDF extracts its SEC
    boilerplate cover-page phrase on one line instead of across the newline
    `us_sec_10k_filing`'s signal requires. This is SC-006's accepted second branch (a clear,
    specific reason), not a crash or a silent wrong match.
    """
    path = "artifacts/raw_pdfs/First_Keystone_Corporation_Annual_Report.pdf"
    with pdfplumber.open(path) as pdf:
        page1_text = pdf.pages[0].extract_text() or ""

    result = classify_document(page1_text, CLASS_SIGNALS)

    assert result.status == "needs_review"
    assert "no document class" in result.reason.lower()


def test_weis_markets_mdna_cross_reference_does_not_trigger_the_10k_class():
    """Regression test for the false positive found while exploring (DOCUMENT_CLASSES.md): Weis
    Markets' own MD&A text says "...filed on Form 10-K with the U.S. Securities and Exchange
    Commission...", which must NOT make it match us_sec_10k_filing — that phrase differs from the
    exact cover-page phrase ("United States\nSecurities and Exchange Commission") this class signals
    on, and abbreviates "U.S." rather than spelling out "United States".
    """
    text = (
        "Item 7. Management's Discussion and Analysis of Financial Condition and Results of "
        "Operations:\nThe following analysis should also be read in conjunction with the Financial "
        "Statements included in the Quarterly Reports on Form 10-Q and the Annual Report on Form "
        "10-K filed with the U.S. Securities and Exchange Commission."
    )

    result = classify_document(text, CLASS_SIGNALS)

    assert result.document_class == "mdna_extract"
