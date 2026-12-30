"""Unit tests for display_text.py — the word-spacing display fix for mdna_extract's raw text.

Every "should fix" case below is copied verbatim from real text seen in this project's actual
Medallion Financial extraction (Report 2's documented pdfplumber word-merging quirk). Every "must
not mangle" case is a real word from this project's own data (company names, financial jargon) that
a naive wordninja.split() call gets wrong (verified by hand before writing this module) — these guard
against exactly that regression.
"""

from folio.display_text import reformat_display_text


def test_fixes_real_merged_table_headers_and_labels():
    assert reformat_display_text("CONSOLIDATEDBALANCESHEETS") == "CONSOLIDATED BALANCE SHEETS"
    assert reformat_display_text("Cashandcashequivalents") == "Cash and cash equivalents"
    assert reformat_display_text("Netloansreceivable") == "Net loans receivable"
    assert reformat_display_text("Allowanceforloanlosses") == "Allowance for loan losses"
    assert (
        reformat_display_text("Loancollateralinprocessofforeclosure")
        == "Loan collateral in process of foreclosure"
    )


def test_fixes_merges_inside_a_realistic_sentence():
    original = (
        "Loans increased $0.4 billion, or 29%, from $1.5 billion as of December31, 2021 to "
        "$1.9 billion as of December31, 2022"
    )
    fixed = reformat_display_text(original)
    assert "December 31" in fixed
    # Numbers and currency are untouched -- this is a word-spacing fix, not a rewrite.
    assert "$0.4 billion" in fixed
    assert "29%" in fixed


def test_does_not_mangle_real_company_names_from_this_projects_own_data():
    for name in ("Bancorp", "Incyte", "Weis", "Medallion", "Charter", "Comcast"):
        assert reformat_display_text(name) == name


def test_does_not_mangle_real_financial_jargon_words():
    for word in (
        "securitization", "reconciliation", "subsidiaries", "collateralized", "amortization",
        "impairment", "shareholders", "contingencies", "headquartered",
    ):
        assert reformat_display_text(word) == word


def test_leaves_already_correctly_spaced_text_unchanged():
    text = "The provision for loan losses was $30.1 million for the year ended December 31, 2022."
    assert reformat_display_text(text) == text


def test_handles_a_possessive_apostrophe_inside_a_merged_run():
    assert reformat_display_text("Totalstockholders'equity") == "Total stockholders' equity"


def test_empty_string_is_a_safe_no_op():
    assert reformat_display_text("") == ""


def test_never_touches_a_thousands_separated_number():
    # The comma here separates digits, not a sentence from a following word — must stay intact,
    # since this project's whole premise is that cited numbers are never altered.
    assert reformat_display_text("$50,166") == "$50,166"
    assert reformat_display_text("Allowanceforloanlosses $ 50,166") == "Allowance for loan losses $ 50,166"


def test_fixes_a_wordninja_plural_suffix_split_without_a_stray_space():
    # wordninja itself splits "originations" as ["origination", "s"] -- must be rejoined as one
    # word, not "origination s".
    assert reformat_display_text("loanoriginations") == "loan originations"


def test_fixes_a_curly_apostrophe_glued_to_the_next_word():
    # Real example from Medallion Financial's balance sheet: "Stockholders\u2019equity".
    assert reformat_display_text("Totalstockholders\u2019equity") == "Total stockholders\u2019 equity"
